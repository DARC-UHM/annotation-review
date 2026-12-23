// Flags and filtering for the good image QA/QC check. The page has every box for taxa that are missing a good image,
// every dot for taxa that have no box, and the good images for taxa that have more than one. goodImageCheck is null on
// every other page.

import { TatorLocalizationType } from '../../static/js/util/tatorLocalizationType.js';

const MISSING = 'missing_good_image';
const NO_BOX = 'no_box';
const MORE_THAN_ONE = 'more_than_one_good_image';

// the flags that can be filtered, taxa missing a good image are shown when neither filter is on
export const GOOD_IMAGE_FILTERS = [NO_BOX, MORE_THAN_ONE];

export const isNo = (filterInput) => ['no', 'false'].includes(filterInput.toLowerCase());

let shownFilter = null;
let shownUuids = new Set();

// Shows the taxa with the flag that's being filtered, or the taxa missing a good image if there isn't one. The records
// are only picked again when the filters change, so a record doesn't disappear (or move to another page) right after
// it's toggled.
export function filterByGoodImageFlag(annotationList, filterObj) {
    const filterKey = JSON.stringify(filterObj);
    if (filterKey !== shownFilter) {
        const filterFlags = GOOD_IMAGE_FILTERS.filter((flag) => filterObj[flag] && !isNo(filterObj[flag]));
        const flagsToShow = filterFlags.length ? filterFlags : [MISSING];
        const counts = countGoodImages();
        const shown = annotations.filter((annotation) => {
            const flag = getFlag(counts[getTaxonKey(annotation)]);
            return flagsToShow.every((flagToShow) => flagToShow === flag)
                && isBox(annotation) === (flag !== NO_BOX)
                && (flag !== MORE_THAN_ONE || annotation.good_image);
        });
        shownUuids = new Set(shown.map((annotation) => annotation.observation_uuid));
        shownFilter = filterKey;
    }
    return annotationList.filter((annotation) => shownUuids.has(annotation.observation_uuid));
}

// updates the counts at the top of the page and the note on each row
export function updateGoodImageFlags() {
    if (!goodImageCheck) {
        return;
    }
    const counts = countGoodImages();
    const taxaFlags = Object.values(counts).map(getFlag);
    $('.goodImageFlag').each((_, element) => {
        const taxaCount = taxaFlags.filter((flag) => flag === element.dataset.flag).length;
        $(element).toggleClass('warningText', taxaCount > 0).find('.goodImageFlagCount').text(taxaCount);
    });

    $('.goodImageNote').each((_, note) => {
        const annotation = annotations.find((anno) => anno.observation_uuid.toString() === note.dataset.uuid);
        const count = counts[getTaxonKey(annotation)];
        const flagNotes = {
            [MISSING]: 'No good image for this taxon',
            [NO_BOX]: 'No box for this taxon',
            [MORE_THAN_ONE]: `Review: ${count} good images for this taxon`,
        };
        $(note).text(flagNotes[getFlag(count)] ?? '');
    });
}

const isBox = (annotation) => TatorLocalizationType.isBox(annotation.all_localizations[0].type);

// matches _get_taxon_key in tator_base_qaqc_processor.py
function getTaxonKey(annotation) {
    return [annotation.scientific_name, annotation.tentative_id, annotation.morphospecies]
        .map((value) => (!value || ['-', '--'].includes(value) ? '' : value))
        .join('~');
}

// {taxonKey: number of good images} for every taxon on the page, using the current state of the toggles. The number is
// null if the taxon has no box.
function countGoodImages() {
    const counts = {};
    for (const annotation of annotations) {
        const key = getTaxonKey(annotation);
        // a renamed record can join a taxon whose one good image isn't on this page
        counts[key] ??= goodImageCheck.single_image_taxa.includes(key) ? 1 : null;
        if (isBox(annotation)) {
            counts[key] += annotation.good_image ? 1 : 0;
        }
    }
    return counts;
}

// a taxon has at most one flag
function getFlag(goodImageCount) {
    if (goodImageCount === null) {
        return NO_BOX;
    }
    if (goodImageCount === 0) {
        return MISSING;
    }
    return goodImageCount > 1 ? MORE_THAN_ONE : null;
}
