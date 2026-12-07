import datetime
import math
import re
import sys

from flask import session

from application.tator.tator_base_qaqc_processor import TatorBaseQaqcProcessor
from application.util.constants import TERM_NORMAL, TERM_RED, TERM_YELLOW
from application.tator.tator_type import TatorLocalizationType


class TatorDropcamQaqcProcessor(TatorBaseQaqcProcessor):
    SEAFLOOR_IMAGE_ATTRIBUTE = 'Seafloor Image'

    def __init__(
            self,
            project_id: int,
            section_ids: list[str],
            tator_url: str,
            darc_review_url: str = None,
    ):
        super().__init__(
            project_id=project_id,
            section_ids=section_ids,
            darc_review_url=darc_review_url,
            tator_url=tator_url,
        )

    def check_attracted_not_attracted(self, attracted_dict: dict):
        """
        Finds all records that are marked as "attracted" but are saved as "not attracted" in the attracted_dict, and
        vice versa. Also flags all records with taxa that are marked as "attracted/not attracted" in the attracted_dict.
        """
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                scientific_name = localization['attributes'].get('Scientific Name')
                if scientific_name not in attracted_dict.keys() or attracted_dict[scientific_name] == 2:
                    localization['problems'] = 'Scientific Name, Attracted'
                    records_of_interest.append(localization)
                elif localization['attributes'].get('Attracted') == 'Attracted' and attracted_dict[scientific_name] == 0:
                    localization['problems'] = 'Scientific Name, Attracted'
                    records_of_interest.append(localization)
                elif localization['attributes'].get('Attracted') == 'Not Attracted' and attracted_dict[scientific_name] == 1:
                    localization['problems'] = 'Scientific Name, Attracted'
                    records_of_interest.append(localization)
            section.localizations = records_of_interest
        self.process_records()

    def check_same_name_qualifier(self):
        """
        Finds records that have the same scientific name/tentative ID combo but a different qualifier.
        """
        scientific_name_qualifiers = {}
        problem_scientific_names = set()
        for section in self.sections:
            # first pass: build dict of scientific name/tentative ID combos and their qualifiers, add to problem set if mismatch
            for localization in section.localizations:
                scientific_name = f'{localization["attributes"].get("Scientific Name")}{" (" + localization["attributes"]["Tentative ID"] + "?)" if localization["attributes"].get("Tentative ID") else ""}'
                if scientific_name not in scientific_name_qualifiers.keys():
                    scientific_name_qualifiers[scientific_name] = localization['attributes'].get('Qualifier')
                else:
                    if scientific_name_qualifiers[scientific_name] != localization['attributes'].get('Qualifier'):
                        problem_scientific_names.add(scientific_name)
        for section in self.sections:
            # second pass: add records with problem scientific names to records of interest
            records_of_interest = []
            for localization in section.localizations:
                scientific_name = f'{localization["attributes"].get("Scientific Name")}{" (" + localization["attributes"]["Tentative ID"] + "?)" if localization["attributes"].get("Tentative ID") else ""}'
                if scientific_name in problem_scientific_names:
                    localization['problems'] = 'Scientific Name, Qualifier'
                    records_of_interest.append(localization)
            section.localizations = records_of_interest
        self.process_records()

    def check_non_target_not_attracted(self):
        """
        Finds records that are marked as "non-target" but are marked as "attracted".
        """
        for section in self.sections:
            records_of_interest = []
            for localization in section.localizations:
                attracted = localization['attributes'].get('Attracted')
                reason = localization['attributes'].get('Reason')
                if 'Non-target' in reason and attracted != 'Not Attracted':
                    localization['problems'] = 'Attracted, Reason'
                    records_of_interest.append(localization)
            section.localizations = records_of_interest
        self.process_records()

    def get_unique_taxa(self):
        self.fetch_start_times()
        self.process_records(get_timestamp=True)
        unique_taxa = {}
        for record in self.final_records:
            scientific_name = record.get('scientific_name')
            tentative_id = record.get('tentative_id', '')
            morphospecies = record.get('morphospecies', '')
            key = f'{scientific_name}:{tentative_id}:{morphospecies}'
            if key not in unique_taxa.keys():
                # add new unique taxa to dict
                unique_taxa[key] = {
                    'scientific_name': scientific_name,
                    'tentative_id': tentative_id,
                    'morphospecies': morphospecies,
                    'box_count': 0,
                    'dot_count': 0,
                    'first_box': '',
                    'first_dot': '',
                }
            for localization in record['all_localizations']:
                # increment box/dot counts, set first box/dot and TOFA
                if TatorLocalizationType.is_box(localization['type']):
                    unique_taxa[key]['box_count'] += 1
                    if not record.get('timestamp'):
                        continue
                    first_box = unique_taxa[key]['first_box']
                    observed_timestamp = datetime.datetime.strptime(record['timestamp'], self.BOTTOM_TIME_FORMAT)
                    if not first_box or observed_timestamp < datetime.datetime.strptime(first_box, self.BOTTOM_TIME_FORMAT):
                        unique_taxa[key]['first_box'] = record['timestamp']
                        unique_taxa[key]['first_box_url'] = f'{self.tator_url}/{self.project_id}/annotation/{record["media_id"]}?frame={record["frame"]}&selected_entity={localization["elemental_id"]}'
                elif TatorLocalizationType.is_dot(localization['type']):
                    unique_taxa[key]['dot_count'] += 1
                    if not record.get('timestamp'):
                        continue
                    first_dot = unique_taxa[key]['first_dot']
                    observed_timestamp = datetime.datetime.strptime(record['timestamp'], self.BOTTOM_TIME_FORMAT)
                    if not first_dot or observed_timestamp < datetime.datetime.strptime(first_dot, self.BOTTOM_TIME_FORMAT):
                        unique_taxa[key]['first_dot'] = record['timestamp']
                        unique_taxa[key]['first_dot_url'] = f'{self.tator_url}/{self.project_id}/annotation/{record["media_id"]}?frame={record["frame"]}&selected_entity={localization["elemental_id"]}'
        self.final_records = unique_taxa

    def get_max_n(self):
        """
        Finds the highest dot count for each unique scientific name, tentative ID, and morphospecies combo per
        deployment. Ignores non-attracted taxa.
        """
        self.process_records(get_dropcam_fieldbook_data=True)
        deployment_taxa = {}
        unique_taxa = {}
        for record in self.final_records:
            scientific_name = record.get('scientific_name')
            tentative_id_suffix = f' ({record["tentative_id"]}?)' if record.get('tentative_id') else ''
            morphospecies_suffix = f' ({record["morphospecies"]})' if record.get('morphospecies') else ''
            unique_name = f'{scientific_name}{tentative_id_suffix}{morphospecies_suffix}'
            if record.get('count', 0) < 1 or record.get('attracted') == 'Not Attracted':
                continue
            if unique_name not in unique_taxa.keys():
                unique_taxa[unique_name] = {
                    'unique_name': unique_name,
                    'phylum': record.get('phylum'),
                    'class': record.get('class'),
                    'order': record.get('order'),
                    'family': record.get('family'),
                    'genus': record.get('genus'),
                    'species': record.get('species'),
                }
            if record['video_sequence_name'] not in deployment_taxa.keys():
                deployment_taxa[record['video_sequence_name']] = {
                    'depth_m': record.get('depth_m'),
                    'max_n_dict': {},
                }
            if unique_name not in deployment_taxa[record['video_sequence_name']]['max_n_dict'].keys():
                # add new unique taxa to dict
                deployment_taxa[record['video_sequence_name']]['max_n_dict'][unique_name] = {
                    'max_n': record['count'],
                    'max_n_url': f'{self.tator_url}/{self.project_id}/annotation/{record["media_id"]}?frame={record["frame"]}',
                }
            else:
                # check for new max N
                if record['count'] > deployment_taxa[record['video_sequence_name']]['max_n_dict'][unique_name]['max_n']:
                    deployment_taxa[record['video_sequence_name']]['max_n_dict'][unique_name]['max_n'] = record['count']
                    deployment_taxa[record['video_sequence_name']]['max_n_dict'][unique_name]['max_n_url'] = f'{self.tator_url}/{self.project_id}/annotation/{record["media_id"]}?frame={record["frame"]}'
        # convert unique taxa to list for sorting
        unique_taxa_list = list(unique_taxa.values())
        unique_taxa_list.sort(key=lambda x: (
            x['phylum'] if x.get('phylum') else '',
            x['class'] if x.get('class') else '',
            x['order'] if x.get('order') else '',
            x['family'] if x.get('family') else '',
            x['genus'] if x.get('genus') else '',
            x['species'] if x.get('species') else '',
        ))
        self.final_records = {
            'deployments': deployment_taxa,
            'unique_taxa': [taxa['unique_name'] for taxa in unique_taxa_list],
        }

    def get_tofa(self):
        """
        Finds the time of first arrival for each unique scientific name, tentative ID, and morphospecies combo per
        deployment. Also shows species accumulation curve. Ignores non-attracted taxa.
        """
        self.fetch_start_times()
        self.process_records(get_timestamp=True, get_dropcam_fieldbook_data=True)
        deployment_taxa = {}
        unique_taxa = {}
        unique_taxa_first_seen = {}
        section_id_indices = {section.section_id: index for index, section in enumerate(self.sections)}
        bottom_time = None
        latest_timestamp = datetime.datetime.fromtimestamp(0)  # to find the duration of the deployment
        for record in self.final_records:
            scientific_name = record.get('scientific_name')
            tentative_id_suffix = f' ({record["tentative_id"]}?)' if record.get('tentative_id') else ''
            morphospecies_suffix = f' ({record["morphospecies"]})' if record.get('morphospecies') else ''
            unique_name = f'{scientific_name}{tentative_id_suffix}{morphospecies_suffix}'
            if not record.get('timestamp'):
                continue
            observed_timestamp = datetime.datetime.strptime(record['timestamp'], self.BOTTOM_TIME_FORMAT)
            this_section = self.sections[section_id_indices[record['section_id']]]
            bottom_time = datetime.datetime.strptime(this_section.bottom_time, self.BOTTOM_TIME_FORMAT)
            if record.get('count', 0) < 1 or record.get('attracted') == 'Not Attracted':
                continue
            if observed_timestamp > latest_timestamp:
                latest_timestamp = observed_timestamp
            if unique_name not in unique_taxa_first_seen.keys():
                unique_taxa_first_seen[unique_name] = observed_timestamp
            else:
                if observed_timestamp < unique_taxa_first_seen[unique_name]:
                    unique_taxa_first_seen[unique_name] = observed_timestamp
            if unique_name not in unique_taxa.keys():
                unique_taxa[unique_name] = {
                    'unique_name': unique_name,
                    'phylum': record.get('phylum'),
                    'class': record.get('class'),
                    'order': record.get('order'),
                    'family': record.get('family'),
                    'genus': record.get('genus'),
                    'species': record.get('species'),
                }
            if record['video_sequence_name'] not in deployment_taxa.keys():
                deployment_taxa[record['video_sequence_name']] = {
                    'depth_m': record.get('depth_m'),
                    'tofa_dict': {},
                }
            time_diff = observed_timestamp - bottom_time if observed_timestamp > bottom_time else datetime.timedelta(0)
            if unique_name not in deployment_taxa[record['video_sequence_name']]['tofa_dict'].keys():
                # add new unique taxa to dict
                deployment_taxa[record['video_sequence_name']]['tofa_dict'][unique_name] = {
                    'tofa': str(time_diff),
                    'tofa_seconds': time_diff.total_seconds(),
                    'tofa_url': f'{self.tator_url}/{self.project_id}/annotation/{record["media_id"]}?frame={record["frame"]}',
                }
            else:
                # check for new tofa
                if time_diff.total_seconds() < deployment_taxa[record['video_sequence_name']]['tofa_dict'][unique_name]['tofa_seconds']:
                    deployment_taxa[record['video_sequence_name']]['tofa_dict'][unique_name]['tofa'] = str(time_diff)
                    deployment_taxa[record['video_sequence_name']]['tofa_dict'][unique_name]['tofa_seconds'] = time_diff.total_seconds()
                    deployment_taxa[record['video_sequence_name']]['tofa_dict'][unique_name]['tofa_url'] = \
                        f'{self.tator_url}/{self.project_id}/annotation/{record["media_id"]}?frame={record["frame"]}'
        # convert unique taxa to list for sorting
        unique_taxa_list = list(unique_taxa.values())
        unique_taxa_list.sort(key=lambda x: (
            x['phylum'] if x.get('phylum') else '',
            x['class'] if x.get('class') else '',
            x['order'] if x.get('order') else '',
            x['family'] if x.get('family') else '',
            x['genus'] if x.get('genus') else '',
            x['species'] if x.get('species') else '',
        ))
        if len(unique_taxa_list) == 0:
            print(f'{TERM_RED}ERROR: Unable to calculate TOFA. Missing start times?{TERM_NORMAL}')
            self.final_records = {
                'deployments': deployment_taxa,
                'unique_taxa': [],
                'deployment_time': 0,
                'accumulation_data': [],
            }
            return
        # rounding up to nearest hour
        deployment_time = datetime.timedelta(hours=math.ceil((latest_timestamp - bottom_time).total_seconds() / 3600))
        accumulation_data = []  # just a list of the number of unique taxa seen at each hour
        for hour in range(1, deployment_time.seconds // 3600 + 1):
            accumulation_data.append(len([
                taxa for taxa in unique_taxa_first_seen.values() if taxa < bottom_time + datetime.timedelta(hours=hour)
            ]))
        self.final_records = {
            'deployments': deployment_taxa,
            'unique_taxa': [taxa['unique_name'] for taxa in unique_taxa_list],
            'deployment_time': deployment_time.seconds // 3600,
            'accumulation_data': accumulation_data,
        }

    def get_seafloor_images(self, media_list: list[dict]):
        """
        Finds every seafloor image frame recorded in the "Seafloor Image" media attribute, grouped by deployment.
        A deployment is marked as missing if none of its clips have a seafloor image. A clip can list several frames
        (e.g. when the camera rotates on station). Values that contain no frame numbers are kept as invalid so they
        can be fixed instead of silently disappearing.
        """
        media_by_section = self._group_media_by_section(media_list)
        seafloor_images = {}
        for section in self.sections:
            images = []
            invalid_values = []
            for media in media_by_section.get(int(section.section_id), []):
                frames, invalid_value = self._parse_seafloor_frames(media['attributes'].get(self.SEAFLOOR_IMAGE_ATTRIBUTE))
                if invalid_value:
                    invalid_values.append({'media_name': media['name'], 'raw_value': invalid_value})
                for frame in frames:
                    images.append({
                        'media_id': media['id'],
                        'media_name': media['name'],
                        'frame': frame,
                        'frame_url': f'/tator/frame/{media["id"]}/{frame}',
                        'tator_url': f'{self.tator_url}/{self.project_id}/annotation/{media["id"]}?frame={frame}',
                    })
            images.sort(key=lambda image: (image['media_name'], image['frame']))
            seafloor_images[section.deployment_name] = {
                'images': images,
                'invalid_values': invalid_values,
                'missing': len(images) == 0,
            }
            print(f'Found {len(images)} seafloor images for {section.deployment_name}')
        self.final_records = seafloor_images

    @classmethod
    def remove_seafloor_frame(cls, raw_value, frame: int) -> str | None:
        """
        Returns the "Seafloor Image" value with the given frame taken out, e.g. removing 480 from "120, 480" gives "120",
        and removing the last frame gives "". Returns None if the value doesn't have that frame (e.g. someone already
        removed it). The remaining frames are written back as a comma separated list.
        """
        frames, _ = cls._parse_seafloor_frames(raw_value)
        if frame not in frames:
            return None
        frames.remove(frame)  # only the first match, so a frame entered twice still has one row left on the page
        return ', '.join(str(remaining_frame) for remaining_frame in frames)

    def get_summary(self):
        self.fetch_start_times()
        self.process_records(get_timestamp=True, get_dropcam_fieldbook_data=True, get_dropcam_substrates=True)

    def fetch_start_times(self):
        if 'media_timestamps' not in session.keys():
            session['media_timestamps'] = {}
        for section in self.sections:
            print(f'Fetching media start times for {section.deployment_name}...', end='')
            sys.stdout.flush()
            for media in self.tator_client.get_medias_for_sections(project_id=self.project_id, section_ids=[int(section.section_id)]):
                # get media start times
                if media['id'] not in session['media_timestamps'].keys():
                    if 'Start Time' in media['attributes'].keys():
                        session['media_timestamps'][media['id']] = media['attributes']['Start Time']
                        session.modified = True
                    else:
                        print(f'{TERM_RED}Warning:{TERM_NORMAL} No start time found for media {media["id"]}')
                        continue
                # get deployment bottom time
                media_arrival_attribute = media['attributes'].get('Arrival')
                if media_arrival_attribute and media_arrival_attribute.strip() != '':
                    video_start_timestamp = datetime.datetime.fromisoformat(media['attributes']['Start Time']).astimezone(datetime.timezone.utc)
                    if 'not observed' in media_arrival_attribute.lower():
                        arrival_frame = 0
                    else:
                        try:
                            arrival_frame = int(media_arrival_attribute.strip().split(' ')[0])
                        except ValueError:
                            error_message = (f'Could not parse Arrival value for media "{media["name"]}". '
                                             f'Expected format like "1234" or "not observed" but got "{media["attributes"]["Arrival"]}".')
                            print(f'\n\n{TERM_RED}ERROR: {error_message}{TERM_NORMAL}')
                            raise ValueError(error_message)
                    media_fps = media.get('fps') or 30
                    deployment_bottom_time = video_start_timestamp + datetime.timedelta(seconds=arrival_frame / media_fps)
                    section.bottom_time = deployment_bottom_time.strftime(self.BOTTOM_TIME_FORMAT)
            print('fetched!')

    def _group_media_by_section(self, media_list: list[dict]) -> dict[int, list[dict]]:
        """
        Groups media by section ID. Uses each media's primary_section so we don't need another Tator call; falls back
        to fetching media one section at a time if any media is missing it.
        """
        if media_list and all(media.get('primary_section') for media in media_list):
            media_by_section = {}
            for media in media_list:
                media_by_section.setdefault(int(media['primary_section']), []).append(media)
            return media_by_section
        print(f'{TERM_YELLOW}Warning:{TERM_NORMAL} Media missing primary_section, fetching media for each section')
        return {
            int(section.section_id): self.tator_client.get_medias_for_sections(
                project_id=self.project_id,
                section_ids=[int(section.section_id)],
            )
            for section in self.sections
        }

    @staticmethod
    def _parse_seafloor_frames(raw_value) -> tuple[list[int], str | None]:
        """
        Returns (frames, invalid_value). Pulls every frame number out of the value, e.g. "1234", "1234, 5678", or
        "1234 5678". Blank values have no frames. Non-blank values without any frame numbers are returned as invalid.
        """
        if raw_value is None:
            return [], None
        if isinstance(raw_value, int):
            return [raw_value], None
        value = str(raw_value).strip()
        if value in ['', '-', '--']:
            return [], None
        frames = [int(frame) for frame in re.findall(r'\d+', value)]
        if not frames:
            return [], value
        return frames, None
