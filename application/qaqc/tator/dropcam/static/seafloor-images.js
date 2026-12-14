import { updateFlashMessages } from '../../../../static/js/util/updateFlashMessages.js';

// how many images load at once, to match the app server's 3 threads (see start.bat, start.command and start.sh)
const IMAGE_LOAD_CONCURRENCY = 3;
// a row counts as near the screen within one screen height above or below it
const NEAR_SCREEN_MARGIN = '100% 0px';

const nearRows = new Set();  // rows on or near the screen right now, their shown image loads before the others
const seenRows = new Set();  // rows that have been near the screen, their slides that aren't shown can load
let loadingCount = 0;

// The rows are server-rendered: with several deployments each row holds all of a deployment's images as slides that
// the arrows flip through, and with one deployment each image has its own row. Deleting an image takes its slide out,
// and the counts at the top are kept in step with the page.

function getSlides(row) {
    return [...row.querySelectorAll('.seafloorSlide')];
}

function getSlideInfos(row) {
    return [...row.querySelectorAll('.seafloorSlideInfo')];
}

function getDeploymentRows(deploymentName) {
    return [...document.querySelectorAll('#seafloorImageRows tr.seafloorRow')]
        .filter((row) => row.dataset.deployment === deploymentName);
}

function getActiveIndex(row) {
    return getSlides(row).findIndex((slide) => !slide.hidden);
}

// shows the slide at the given index (wrapping around at either end) along with its info
function showSlide(row, index) {
    const slides = getSlides(row);
    const activeIndex = (index + slides.length) % slides.length;
    slides.forEach((slide, slideIndex) => { slide.hidden = slideIndex !== activeIndex; });
    getSlideInfos(row).forEach((info, infoIndex) => { info.hidden = infoIndex !== activeIndex; });
    startLoading(slides[activeIndex].querySelector('img'));  // in case it's shown before the background loading reaches it
}

function updateCounts() {
    const missingCount = document.querySelectorAll('#seafloorImageRows tr[data-missing]').length;
    $('#imageCount').text(document.querySelectorAll('#seafloorImageRows .seafloorSlide').length);
    $('#missingCount').text(missingCount);
    $('#missingCountContainer').toggleClass('warningText', missingCount > 0);
}

// numbers the deployment's images ("2 of 5") across all of its rows, on page load and after a delete
function renumberImages(deploymentName) {
    const infos = getDeploymentRows(deploymentName).flatMap(getSlideInfos);
    infos.forEach((info, index) => {
        info.querySelector('.image-number').textContent = `${index + 1} of ${infos.length}`;
    });
}

function showMissing(row) {
    row.setAttribute('data-missing', '');
    row.querySelector('.deploymentInfo').classList.add('warningText');
    row.querySelector('.missingInfo').hidden = false;
    row.querySelector('.seafloorCarousel').remove();
    row.querySelector('.missingImage').hidden = false;
}

// takes a deleted image's slide out. A row left without images is removed if the deployment still has images in other
// rows, otherwise it becomes the deployment's "missing" row
function removeSlide(row, slide) {
    const deploymentName = row.dataset.deployment;
    const slideIndex = getSlides(row).indexOf(slide);
    getSlideInfos(row)[slideIndex].remove();
    slide.remove();
    const remainingCount = getSlides(row).length;
    if (remainingCount) {
        showSlide(row, Math.min(slideIndex, remainingCount - 1));
        if (remainingCount < 2) {
            row.querySelectorAll('.carouselButton').forEach((button) => button.remove());
        }
    } else if (getDeploymentRows(deploymentName).some((deploymentRow) => getSlides(deploymentRow).length)) {
        row.remove();
    } else {
        showMissing(row);
    }
    renumberImages(deploymentName);
    updateCounts();
}

async function deleteSeafloorImage(row, slide) {
    const { mediaId, frame, clip } = slide.dataset;
    $('#deleteSeafloorImageButton').prop('disabled', true);
    try {
        const res = await fetch(`/qaqc/tator/dropcam/media/${mediaId}/seafloor-image/${frame}`, { method: 'DELETE' });
        const body = await res.json().catch(() => ({}));
        if (res.ok) {
            removeSlide(row, slide);
            // the clip's other frames are still listed, so show them the value now saved in Tator
            document.querySelectorAll(`.seafloorSlideInfo[data-media-id="${mediaId}"] .rawValue`).forEach((rawValue) => {
                rawValue.textContent = `"${body.seafloor_image}"`;
            });
            updateFlashMessages(`Removed frame ${frame} from ${clip}`, 'success');
        } else if (res.status === 409) {
            // the frame was already taken out in Tator, so the slide is stale either way
            removeSlide(row, slide);
            updateFlashMessages(body.error, 'info');
        } else {
            updateFlashMessages(`Unable to delete seafloor image: ${body.error || res.statusText}`, 'danger');
        }
    } catch (error) {
        updateFlashMessages('Unable to delete seafloor image - please try again', 'danger');
    } finally {
        $('#deleteSeafloorImageButton').prop('disabled', false);
        $('#deleteSeafloorImageModal').modal('hide');
    }
}

// swaps the frame's loading spinner for the image once it loads. Resolves once the image has loaded or failed
function watchImageLoad(img) {
    const frame = img.closest('.seafloorFrame');
    const spinner = frame.querySelector('.spinner-border');
    return new Promise((resolve) => {
        const finish = () => {
            if (img.naturalWidth) {
                spinner.remove();
                img.closest('a').hidden = false;
                frame.classList.add('border-0');
            } else {
                spinner.replaceWith('Unable to load image');
            }
            resolve();
        };
        if (img.complete) {
            finish();
            return;
        }
        img.addEventListener('load', finish, { once: true });
        img.addEventListener('error', finish, { once: true });
    });
}

// gives an image that is waiting in data-src its src, so it starts loading. Resolves once it has loaded or failed
function startLoading(img) {
    if (!img.dataset.src) {
        return Promise.resolve();  // already started, e.g. its slide was shown with the arrows
    }
    img.src = img.dataset.src;
    img.removeAttribute('data-src');
    return watchImageLoad(img);
}

// picks the image to load next, from the top down within each group:
// 1. the shown image of rows near the screen
// 2. the shown image of every other row, so the whole page fills in
// 3. the slides that aren't shown, but only in rows that have been near the screen
function getNextImage() {
    const rows = [...document.querySelectorAll('#seafloorImageRows tr.seafloorRow')];
    const getWaitingShownImage = (row) => row.querySelector('.seafloorSlide:not([hidden]) img[data-src]');
    return rows.filter((row) => nearRows.has(row)).map(getWaitingShownImage).find(Boolean)
        || rows.map(getWaitingShownImage).find(Boolean)
        || rows.filter((row) => seenRows.has(row)).map((row) => row.querySelector('img[data-src]')).find(Boolean);
}

// starts loading images until IMAGE_LOAD_CONCURRENCY are loading, and again each time one finishes
function loadNextImages() {
    while (loadingCount < IMAGE_LOAD_CONCURRENCY) {
        const img = getNextImage();
        if (!img) {
            return;
        }
        loadingCount += 1;
        startLoading(img).then(() => {
            loadingCount -= 1;
            loadNextImages();
        });
    }
}

// keeps track of the rows near the screen as the page scrolls, and moves their images up the queue
function watchRowsNearScreen() {
    const observer = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
            if (entry.isIntersecting) {
                nearRows.add(entry.target);
                seenRows.add(entry.target);
            } else {
                nearRows.delete(entry.target);
            }
        });
        loadNextImages();
    }, { rootMargin: NEAR_SCREEN_MARGIN });
    document.querySelectorAll('#seafloorImageRows tr.seafloorRow').forEach((row) => observer.observe(row));
    loadNextImages();  // start from the top right away, the observer only reorders (it doesn't run in background tabs)
}

$(document).ready(() => {
    updateCounts();
    const rows = [...document.querySelectorAll('#seafloorImageRows tr.seafloorRow')];
    new Set(rows.map((row) => row.dataset.deployment)).forEach(renumberImages);
    watchRowsNearScreen();
    $('#seafloorImageRows').on('click', '.carouselButton', (event) => {
        const row = event.currentTarget.closest('tr');
        showSlide(row, getActiveIndex(row) + Number(event.currentTarget.dataset.step));
    });

    let rowToDelete = null;
    let slideToDelete = null;
    $('#deleteSeafloorImageModal').on('show.bs.modal', (event) => {
        rowToDelete = event.relatedTarget.closest('tr');
        slideToDelete = getSlides(rowToDelete)[getActiveIndex(rowToDelete)];
        const { deployment } = rowToDelete.dataset;
        const { frame, clip } = slideToDelete.dataset;
        $('#deleteSeafloorImageFrame').text(frame);
        $('#deleteSeafloorImageClip').text(clip);
        $('#deleteSeafloorImageDeployment').text(deployment);
        $('#deleteSeafloorImageLastWarning').toggle(getDeploymentRows(deployment).flatMap(getSlides).length === 1);
    });
    $('#deleteSeafloorImageForm').on('submit', (event) => {
        event.preventDefault();
        if (rowToDelete && slideToDelete) {
            deleteSeafloorImage(rowToDelete, slideToDelete);
        }
    });
});
