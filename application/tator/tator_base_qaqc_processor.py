from abc import abstractmethod, ABC

import sys
from typing import Optional

from application.tator.image_guide_presentation import ImageGuidePresentation
from application.tator.tator_localization_processor import TatorLocalizationProcessor
from application.tator.tator_attribute import TatorLocalizationAttribute, TatorQualifier, TatorReason
from application.tator.tator_type import TatorLocalizationType

# the attributes that together identify a unique taxon
TAXON_ATTRIBUTES = (
    TatorLocalizationAttribute.SCIENTIFIC_NAME,
    TatorLocalizationAttribute.TENTATIVE_ID,
    TatorLocalizationAttribute.MORPHOSPECIES,
)


class TatorBaseQaqcProcessor(TatorLocalizationProcessor, ABC):
    """
    Fetches annotation information from the Tator given a project id, section id, and list of deployments.
    Filters and formats the annotations for the various QA/QC checks.
    """
    def __init__(
        self,
        project_id: int,
        section_ids: list[str],
        tator_url: str,
        darc_review_url: str,
        media_list: Optional[list[dict]] = None,
    ):
        super().__init__(
            project_id=project_id,
            section_ids=section_ids,
            darc_review_url=darc_review_url,
            tator_url=tator_url,
            media_list=media_list,
        )

    def check_names_accepted(self):
        """
        Finds records with a scientific name or tentative ID that is not accepted in WoRMS
        """
        print('Checking for accepted names...')
        sys.stdout.flush()
        checked = {}
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                flag_record = False
                scientific_name = localization['attributes'].get(TatorLocalizationAttribute.SCIENTIFIC_NAME)
                tentative_id = localization['attributes'].get(TatorLocalizationAttribute.TENTATIVE_ID)
                if scientific_name not in checked.keys():
                    if scientific_name in self.phylogeny.data:
                        checked[scientific_name] = True
                    else:
                        if self.phylogeny.fetch_worms(scientific_name):
                            checked[scientific_name] = True
                        else:
                            localization['problems'] = 'Scientific Name'
                            checked[scientific_name] = False
                            flag_record = True
                elif not checked[scientific_name]:
                    localization['problems'] = 'Scientific Name'
                    flag_record = True
                if tentative_id:
                    if tentative_id not in checked.keys():
                        if tentative_id in self.phylogeny.data:
                            checked[tentative_id] = True
                        else:
                            if self.phylogeny.fetch_worms(tentative_id):
                                checked[tentative_id] = True
                            else:
                                localization['problems'] = 'Tentative ID'
                                checked[tentative_id] = False
                                flag_record = True
                    elif not checked[tentative_id]:
                        localization['problems'] = 'Tentative ID' if 'problems' not in localization.keys() else 'Scientific Name, Tentative ID'
                        flag_record = True
                if flag_record:
                    records_of_interest.append(localization)
            print(f'Found {len(records_of_interest)} localizations with unaccepted names from {section.deployment_name}!')
            section.localizations = records_of_interest
        self.process_records(no_match_records={key for key in checked.keys() if not checked[key]})  # don't try to fetch again for names we already know are unaccepted

    def check_missing_qualifier(self):
        """
        Finds records that are classified higher than species but *don't* have a qualifier set (usually '--'). Also
        finds records that are classified to species but *do* have a qualifier set. This check needs to call
        process_records first to populate phylogeny.
        """
        self.process_records()
        actual_final_records = []
        for record in self.final_records:
            if not record.get('species') and record.get('qualifier', TatorQualifier.UNSET) == TatorQualifier.UNSET:
                record['problems'] = 'Scientific Name, Qualifier'
                actual_final_records.append(record)
            elif record.get('species') and record.get('qualifier', TatorQualifier.UNSET) != TatorQualifier.UNSET:
                record['problems'] = 'Scientific Name, Qualifier'
                actual_final_records.append(record)
        self.final_records = actual_final_records

    def check_stet_reason(self):
        """
        Finds records that have a qualifier of 'stet' but no reason set.
        """
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                if localization['attributes'].get(TatorLocalizationAttribute.QUALIFIER) == TatorQualifier.STET \
                        and localization['attributes'].get(TatorLocalizationAttribute.REASON, TatorReason.UNSET) == TatorReason.UNSET:
                    localization['problems'] = 'Qualifier, Reason'
                    records_of_interest.append(localization)
            section.localizations = records_of_interest
        self.process_records()

    def get_all_tentative_ids_and_morphospecies(self):
        """
        Finds every record with a tentative ID or morphospecies. Also checks whether or not the tentative ID is in the same
        phylogenetic group as the scientific name.
        """
        no_match_records = set()
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                tentative_id = localization['attributes'].get(TatorLocalizationAttribute.TENTATIVE_ID)
                morphospecies = localization['attributes'].get(TatorLocalizationAttribute.MORPHOSPECIES)
                is_record_of_interest = False
                localization_problems = ''
                if tentative_id and tentative_id not in ['--', '-', '']:
                    is_record_of_interest = True
                    localization_problems += 'Tentative ID'
                if morphospecies and morphospecies not in ['--', '-', '']:
                    is_record_of_interest = True
                    localization_problems += ' Morphospecies'
                if is_record_of_interest:
                    records_of_interest.append(localization)
                    localization['problems'] = localization_problems
            section.localizations = records_of_interest
        self.process_records()  # process first to make sure phylogeny is populated
        for localization in self.final_records:
            tentative_id = localization.get('tentative_id')
            if not tentative_id:
                continue  # morphospecies-only record, no tentative ID phylogeny to check
            phylogeny_match = False
            if tentative_id not in self.phylogeny.data:
                if tentative_id not in no_match_records:
                    if not self.phylogeny.fetch_worms(tentative_id):
                        no_match_records.add(tentative_id)
                        localization['problems'] += ' phylogeny no match'
                        continue
                else:
                    localization['problems'] += ' phylogeny no match'
                    continue
            for value in self.phylogeny.data[tentative_id].values():
                if value == localization['scientific_name']:
                    phylogeny_match = True
                    break
            if not phylogeny_match:
                localization['problems'] += ' phylogeny no match'
        self.phylogeny.save()

    def get_all_notes_and_remarks(self):
        """
        Finds every record with a note or remark.
        """
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                notes = localization['attributes'].get(TatorLocalizationAttribute.NOTES)
                id_remarks = localization['attributes'].get(TatorLocalizationAttribute.IDENTIFICATION_REMARKS)
                has_note = notes and notes not in ['--', '-', '']
                has_remark = id_remarks and id_remarks not in ['--', '-', '']
                if has_note and has_remark:
                    localization['problems'] = 'Notes, ID Remarks'
                    records_of_interest.append(localization)
                elif has_note:
                    localization['problems'] = 'Notes'
                    records_of_interest.append(localization)
                elif has_remark:
                    localization['problems'] = 'ID Remarks'
                    records_of_interest.append(localization)
            section.localizations = records_of_interest
        self.process_records()

    def get_re_examined(self):
        """
        Finds all records that have a reason of "to be re-examined"
        """
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                if localization['attributes'].get(TatorLocalizationAttribute.REASON) == TatorReason.TO_BE_RE_EXAMINED:
                    records_of_interest.append(localization)
            section.localizations = records_of_interest
        self.process_records()

    def check_exists_in_image_references(self, image_refs: dict):
        """
        Finds records that do not exist in the image references db (combo scientific name, tentative ID,
        and morphospecies). Also flags records with both tentative ID and morphospecies set.
        """
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                image_ref_key = localization['attributes'].get(TatorLocalizationAttribute.SCIENTIFIC_NAME)
                tentative_id = localization['attributes'].get(TatorLocalizationAttribute.TENTATIVE_ID)
                morphospecies = localization['attributes'].get(TatorLocalizationAttribute.MORPHOSPECIES)
                if tentative_id and morphospecies:
                    localization['problems'] = 'Tentative ID, Morphospecies'
                    records_of_interest.append(localization)
                    continue
                if tentative_id and tentative_id != '':
                    image_ref_key += f'~tid={tentative_id}'
                if morphospecies and morphospecies != '':
                    image_ref_key += f'~m={morphospecies}'
                if image_ref_key not in image_refs:
                    records_of_interest.append(localization)
            section.localizations = records_of_interest
        self.process_records()

    def check_good_images(self) -> dict:
        """
        Finds the records to check for taxa (scientific name, tentative ID, and morphospecies combos) that have:
            - no good image: every box
            - no box: every dot, since only boxes count as images
            - more than one good image: every good image

        :return: 'single_image_taxa' (keys of taxa that have exactly one good image, these aren't in the final records)
        """
        good_images = {}  # {taxon_key: set of image keys}, only includes taxa that have a box
        for section in self.sections:
            for localization in section.localizations:
                if TatorLocalizationType.is_box(localization['type']):
                    taxon_images = good_images.setdefault(self._get_taxon_key(localization), set())
                    if localization['attributes'].get(TatorLocalizationAttribute.GOOD_IMAGE):
                        taxon_images.add(self._get_image_key(localization))
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                taxon_key = self._get_taxon_key(localization)
                if TatorLocalizationType.is_dot(localization['type']):
                    if taxon_key not in good_images:
                        records_of_interest.append(localization)
                    continue
                taxon_images = good_images[taxon_key]
                # keep all the boxes that share a good image, so editing the record updates every one of them
                is_extra_image = len(taxon_images) > 1 and self._get_image_key(localization) in taxon_images
                if not taxon_images or is_extra_image:
                    records_of_interest.append(localization)
            section.localizations = records_of_interest
        self.process_records()
        return {
            'single_image_taxa': sorted('~'.join(key) for key, images in good_images.items() if len(images) == 1),
        }

    @staticmethod
    def _get_taxon_key(localization: dict) -> tuple[str, str, str]:
        """
        Blank values can be saved as None, '', '-', or '--', these all count as the same taxon. The front end builds the
        same key in good-image-check.js.
        """
        values = [localization['attributes'].get(field) for field in TAXON_ATTRIBUTES]
        return tuple('' if value in (None, '', '-', '--') else value for value in values)

    @staticmethod
    def _get_image_key(localization: dict) -> tuple:
        """
        Boxes with the same image key are combined into one record (with one good image toggle) by process_records.
        """
        attributes = localization['attributes']
        return (
            localization['media'],
            localization['frame'],
            localization['type'],
            *(attributes.get(field) for field in (*TAXON_ATTRIBUTES, TatorLocalizationAttribute.UPON)),
        )

    @abstractmethod
    def get_unique_taxa(self):
        """
        Finds every unique scientific name, tentative ID, and morphospecies combo and box/dot info.
        """
        pass

    @abstractmethod
    def get_summary(self):
        """
        Returns a summary of the final records.
        """
        pass

    def download_image_guide(self, reviewers: list[str]):
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                if localization['attributes'].get(TatorLocalizationAttribute.GOOD_IMAGE):
                    records_of_interest.append(localization)
            section.localizations = records_of_interest
            print(f'{len(section.localizations)} good images in section {section.deployment_name}')
        self.process_records()
        return ImageGuidePresentation(self.tator_client, reviewers=reviewers).build(self.final_records)
