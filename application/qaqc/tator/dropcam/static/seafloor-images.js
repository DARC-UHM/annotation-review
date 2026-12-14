import { updateFlashMessages } from '../../../../static/js/util/updateFlashMessages.js';

// Deletes seafloor images from the server-rendered rows and keeps the counts at the top in step with the page

function getImageRows(deploymentName) {
    return [...document.querySelectorAll('#seafloorImageRows tr[data-media-id]')]
        .filter((row) => row.dataset.deployment === deploymentName);
}

function updateCounts() {
    const missingCount = document.querySelectorAll('#seafloorImageRows tr[data-missing]').length;
    $('#imageCount').text(document.querySelectorAll('#seafloorImageRows tr[data-media-id]').length);
    $('#missingCount').text(missingCount);
    $('#missingCountContainer').toggleClass('warningText', missingCount > 0);
}

// takes a deleted image's row off the page. If it was the deployment's last image, the deployment gets a "missing" row
function removeImageRow(row) {
    const deploymentName = row.dataset.deployment;
    const imageRows = getImageRows(deploymentName).filter((imageRow) => imageRow !== row);
    if (imageRows.length) {
        imageRows.forEach((imageRow, index) => {
            imageRow.querySelector('.image-number').textContent = `${index + 1} of ${imageRows.length}`;
        });
    } else {
        const missingRow = document.getElementById('missingRowTemplate').content.querySelector('tr').cloneNode(true);
        missingRow.dataset.deployment = deploymentName;
        missingRow.querySelector('.values').prepend(deploymentName);
        row.after(missingRow);
    }
    row.remove();
    updateCounts();
}

async function deleteSeafloorImage(row) {
    const { mediaId, frame, clip } = row.dataset;
    $('#deleteSeafloorImageButton').prop('disabled', true);
    try {
        const res = await fetch(`/qaqc/tator/dropcam/media/${mediaId}/seafloor-image/${frame}`, { method: 'DELETE' });
        const body = await res.json().catch(() => ({}));
        if (res.ok) {
            removeImageRow(row);
            updateFlashMessages(`Removed frame ${frame} from ${clip}`, 'success');
        } else if (res.status === 409) {
            // the frame was already taken out in Tator, so the row is stale either way
            removeImageRow(row);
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

$(document).ready(() => {
    updateCounts();
    let rowToDelete = null;
    $('#deleteSeafloorImageModal').on('show.bs.modal', (event) => {
        rowToDelete = event.relatedTarget.closest('tr');
        const { deployment, frame, clip } = rowToDelete.dataset;
        $('#deleteSeafloorImageFrame').text(frame);
        $('#deleteSeafloorImageClip').text(clip);
        $('#deleteSeafloorImageDeployment').text(deployment);
        $('#deleteSeafloorImageLastWarning').toggle(getImageRows(deployment).length === 1);
    });
    $('#deleteSeafloorImageForm').on('submit', (event) => {
        event.preventDefault();
        if (rowToDelete) {
            deleteSeafloorImage(rowToDelete);
        }
    });
});
