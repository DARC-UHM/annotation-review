import datetime
import os
from typing import Optional

import pandas as pd
import requests
import sys

from flask import session
from application.util.constants import TERM_RED, TERM_NORMAL, TERM_YELLOW
from application.tator.tator_attribute import (
    CATEGORICAL_ABUNDANCE_COUNTS,
    TatorCategoricalAbundance,
    TatorLocalizationAttribute,
    TatorMediaAttribute,
    TatorSubstrateAttribute,
)
from application.tator.tator_type import TatorLocalizationType
from application.util.phylogeny_cache import PhylogenyCache
from application.tator.tator_rest_client import TatorRestClient


class TatorLocalizationProcessor:
    """
    Fetches all localization information for a given project/section/deployment list from Tator. Processes
    and sorts data for display on the image review pages.
    """

    BOTTOM_TIME_FORMAT = '%Y-%m-%d %H:%M:%SZ'

    def __init__(
        self,
        project_id: int,
        section_ids: list[str],
        tator_url: str,
        darc_review_url: Optional[str] = None,
        media_list: Optional[list[dict]] = None,
    ):
        self.project_id = project_id
        self.tator_url = tator_url
        self.darc_review_url = darc_review_url
        self.tator_client = TatorRestClient(tator_url, session['tator_token'])
        self.sections = [Section(section_id, self.tator_client) for section_id in section_ids]
        self.final_records: list[dict]|dict = []  # final list formatted for review page
        self.phylogeny = PhylogenyCache()
        self.media_list = media_list

    def fetch_localizations(self):
        print('Fetching localizations...')
        sys.stdout.flush()
        if self.media_list:  # list of media, fetch by media IDs instead of section
            section_map = {int(section.section_id): section for section in self.sections}
            media_ids = [int(media['id']) for media in self.media_list]
            for i in range(0, len(media_ids), 50):
                batch = media_ids[i:i + 50]
                for localization in self.tator_client.get_localizations(self.project_id, media_ids=batch):
                    master_section = localization.get('master_section')
                    section = section_map.get(master_section)
                    if section is None:
                        raise ValueError(
                            f'Localization {localization.get("id")} has master_section {master_section}, which is '
                            f'not among the requested sections {list(section_map.keys())}'
                        )
                    section.localizations.append(localization)
            for section in self.sections:
                print(f'Fetched {len(section.localizations)} localizations for {section.deployment_name}')
        else:
            for section in self.sections:
                section.localizations = self.tator_client.get_localizations(self.project_id, section_id=int(section.section_id))
                print(f'Fetched {len(section.localizations)} localizations for {section.deployment_name}')

    def process_records(
        self,
        no_match_records: set = None,
        get_timestamp: bool = False,
        get_dropcam_fieldbook_data: bool = False,
        get_dropcam_substrates: bool = False,
        sub_media_substrates: dict = None,
    ):
        """
        Processes and organizes localizations.

        :param no_match_records: Set of scientific names and tentative IDs that have already been attempted to match to
            WoRMS and have no match, to avoid redundant WoRMS API calls. This set will be updated with any new names
            that fail to match.
        :param get_timestamp: Whether to calculate observation timestamps based on localization frame and media start
            time.
        :param get_dropcam_fieldbook_data: Whether to fetch data (lat/long, depth, bait type) from the dropcam fieldbook
             on HURLSTOR and attach it to localizations.
        :param get_dropcam_substrates: Whether to fetch substrate information for dropcam deployments from media
            attributes. For dropcams, substrates are part of media attributes. We will fetch them inside this method.
        :param sub_media_substrates: A mapping of media IDs to their substrate state timeline (a list of entries, each
            with a 'frame' key), for sub dives where substrate changes over the course of a video. Substrates are
            States; the caller is expected to fetch them and pass them in here.
        """
        print('Processing localizations...')
        formatted_localizations = []
        expedition_fieldbook = {}  # {section_id: deployments[]}
        dropcam_substrate_cache = {}  # {media_id: substrate_dict}, populated internally as media are looked up
        if 'media_fps' not in session:
            session['media_fps'] = {}

        if no_match_records is None:
            no_match_records = set()

        if get_timestamp or get_dropcam_substrates:
            media_id_map = self._get_media_id_map()  # {media_id: media}
        else:
            media_id_map = {}

        for section in self.sections:
            print(f'Processing localizations for {section.deployment_name}...', end='')
            sys.stdout.flush()
            for localization in section.localizations:
                if not TatorLocalizationType.is_box_or_dot(localization['type']):
                    continue  # we only care about boxes and dots
                attributes = localization['attributes']
                scientific_name = attributes.get(TatorLocalizationAttribute.SCIENTIFIC_NAME)
                cached_phylogeny = self.phylogeny.data.get(scientific_name)
                media_id = localization['media']
                if (cached_phylogeny is None or 'aphia_id' not in cached_phylogeny.keys())\
                        and scientific_name not in no_match_records:
                    if not self.phylogeny.fetch_worms(scientific_name):
                        no_match_records.add(scientific_name)
                localization_dict = {
                    'elemental_id': localization['elemental_id'],
                    'section_id': section.section_id,
                    'all_localizations': {
                        'id': localization['id'],
                        'elemental_id': localization['elemental_id'],
                        'version': localization['version'],
                        'type': localization['type'],
                        'points': [round(localization['x'], 5), round(localization['y'], 5)],
                        'dimensions': [localization['width'], localization['height']] if TatorLocalizationType.is_box(localization['type']) else None,
                    },
                    'type': localization['type'],
                    'video_sequence_name': section.deployment_name,
                    'scientific_name': scientific_name,
                    'count': 0 if TatorLocalizationType.is_box(localization['type']) else 1,
                    'attracted': attributes.get(TatorLocalizationAttribute.ATTRACTED),
                    'upon': attributes.get(TatorLocalizationAttribute.UPON),
                    'size': attributes.get(TatorLocalizationAttribute.SIZE),
                    'categorical_abundance': attributes.get(TatorLocalizationAttribute.CATEGORICAL_ABUNDANCE),
                    'identification_remarks': attributes.get(TatorLocalizationAttribute.IDENTIFICATION_REMARKS),
                    'identified_by': attributes.get(TatorLocalizationAttribute.IDENTIFIED_BY),
                    'notes': attributes.get(TatorLocalizationAttribute.NOTES),
                    'qualifier': attributes.get(TatorLocalizationAttribute.QUALIFIER),
                    'reason': attributes.get(TatorLocalizationAttribute.REASON),
                    'morphospecies': attributes.get(TatorLocalizationAttribute.MORPHOSPECIES),
                    'tentative_id': attributes.get(TatorLocalizationAttribute.TENTATIVE_ID),
                    'good_image': True if attributes.get(TatorLocalizationAttribute.GOOD_IMAGE) else False,
                    'annotator': self._get_annotator_name(localization['created_by']),
                    'frame': localization['frame'],
                    'frame_url': f'/tator/frame/{localization["media"]}/{localization["frame"]}',
                    'media_id': media_id,
                    'problems': localization['problems'] if 'problems' in localization.keys() else None,
                    'do_temp_c': attributes.get(TatorLocalizationAttribute.DO_TEMPERATURE),
                    'do_concentration_salin_comp_mol_L': attributes.get(TatorLocalizationAttribute.DO_CONCENTRATION),
                    'depth_m': attributes.get(TatorLocalizationAttribute.DEPTH),
                }
                if attributes.get(TatorLocalizationAttribute.POSITION):
                    localization_dict['lat'] = round(attributes[TatorLocalizationAttribute.POSITION][1], 4)
                    localization_dict['long'] = round(attributes[TatorLocalizationAttribute.POSITION][0], 4)
                abundance = localization_dict['categorical_abundance']
                if abundance and abundance != TatorCategoricalAbundance.UNSET:
                    if abundance in CATEGORICAL_ABUNDANCE_COUNTS:
                        localization_dict['count'] = CATEGORICAL_ABUNDANCE_COUNTS[abundance]
                    else:
                        print(f'{TERM_RED}Unknown categorical abundance: {abundance}{TERM_NORMAL}')
                if get_timestamp:
                    media = media_id_map[media_id]
                    if TatorLocalizationType.is_sub(localization_dict['type']):
                        fps = media['fps'] or 30
                        if media['attributes'].get(TatorMediaAttribute.START_TIME):
                            media_start_time = datetime.datetime.fromisoformat(media['attributes'][TatorMediaAttribute.START_TIME]).astimezone(datetime.timezone.utc)
                            observation_timestamp = media_start_time + datetime.timedelta(seconds=localization['frame'] / fps)
                            localization_dict['timestamp'] = observation_timestamp.strftime(self.BOTTOM_TIME_FORMAT)
                        else:
                            print(f'{TERM_RED}No start time found for media {media["name"]}. Cannot calculate timestamps.{TERM_NORMAL}')
                    else:
                        if section.bottom_time is None:
                            print(f'{TERM_RED}No Arrival time found for section {section.deployment_name}. Cannot calculate timestamps.{TERM_NORMAL}')
                        else:
                            if media_id not in session['media_timestamps']:
                                raise ValueError(f'Media ID {media["name"]} is missing a "Start Time" in Tator - cannot calculate observation timestamps.')
                            media_fps = media_id_map[media_id]['fps'] or 30
                            camera_bottom_arrival = datetime.datetime.strptime(section.bottom_time, self.BOTTOM_TIME_FORMAT).replace(tzinfo=datetime.timezone.utc)
                            video_start_timestamp = datetime.datetime.fromisoformat(session['media_timestamps'][media_id]).astimezone(datetime.timezone.utc)
                            observation_timestamp = video_start_timestamp + datetime.timedelta(seconds=localization['frame'] / media_fps)
                            time_diff = observation_timestamp - camera_bottom_arrival
                            localization_dict['timestamp'] = observation_timestamp.strftime(self.BOTTOM_TIME_FORMAT)
                            localization_dict['camera_seafloor_arrival'] = camera_bottom_arrival.strftime(self.BOTTOM_TIME_FORMAT)
                            localization_dict['animal_arrival'] = str(datetime.timedelta(
                                days=time_diff.days,
                                seconds=time_diff.seconds
                            )) if observation_timestamp > camera_bottom_arrival else '00:00:00'
                if get_dropcam_fieldbook_data:
                    if not expedition_fieldbook.get(section.section_id):
                        fieldbook_res = requests.get(
                            url=f'{self.darc_review_url}/dropcam-fieldbook/{section.section_id}',
                            headers={'API-Key': os.environ.get('DARC_REVIEW_API_KEY')},
                        )
                        if fieldbook_res.status_code == 200:
                            expedition_fieldbook[section.section_id] = fieldbook_res.json()['deployments']
                        else:
                            print(f'{TERM_RED}Error fetching expedition fieldbook.{TERM_NORMAL}')
                            print(fieldbook_res.text)
                    deployment_name = section.deployment_name.replace('-', '_')  # for DOEX0087_NIU-dscm-02
                    if section.section_id not in expedition_fieldbook.keys():
                        print(f'{TERM_RED}No fieldbook data found for section {section.section_id}{TERM_NORMAL}')
                        raise ValueError(f'No fieldbook data found for section {section.section_id}')
                    deployment_ctd = next((x for x in expedition_fieldbook[section.section_id] if x['deployment_name'] == deployment_name), None)
                    if deployment_ctd:
                        localization_dict['lat'] = deployment_ctd['lat']
                        localization_dict['long'] = deployment_ctd['long']
                        localization_dict['bait_type'] = deployment_ctd['bait_type']
                        localization_dict['depth_m'] = localization_dict['depth_m'] or deployment_ctd['depth_m']
                if get_dropcam_substrates:
                    substrates = dropcam_substrate_cache.get(media_id)
                    if substrates is None:
                        substrates = media_id_map[media_id]["attributes"]
                        dropcam_substrate_cache[media_id] = substrates
                    self._load_substrates(localization_dict, substrates)
                elif sub_media_substrates:
                    substrates = self._get_substrate_for_frame(
                        substrate_entries=sub_media_substrates.get(media_id, []),
                        localization=localization_dict,
                    )
                    if substrates:
                        self._load_substrates(localization_dict, substrates)
                if scientific_name in self.phylogeny.data:
                    for key in self.phylogeny.data[scientific_name].keys():
                        # split to account for worms 'Phylum (Division)' case
                        localization_dict[key.split(' ')[0]] = self.phylogeny.data[scientific_name][key]
                formatted_localizations.append(localization_dict)
            print('processed!')

        if not formatted_localizations:
            print('no records to process!')
            return

        localization_df = pd.DataFrame(formatted_localizations, columns=[
            'elemental_id',
            'section_id',
            'timestamp',
            'camera_seafloor_arrival',
            'animal_arrival',
            'all_localizations',
            'type',
            'video_sequence_name',
            'scientific_name',
            'count',
            'attracted',
            'upon',
            'size',
            'categorical_abundance',
            'identification_remarks',
            'identified_by',
            'notes',
            'qualifier',
            'morphospecies',
            'reason',
            'tentative_id',
            'good_image',
            'annotator',
            'frame',
            'frame_url',
            'media_id',
            'problems',
            'lat',
            'long',
            'depth_m',
            'do_temp_c',
            'do_concentration_salin_comp_mol_L',
            'bait_type',
            'primary_substrate',
            'secondary_substrate',
            'bedforms',
            'relief',
            'substrate_notes',
            'deployment_notes',
            'phylum',
            'class',
            'subclass',
            'order',
            'suborder',
            'family',
            'subfamily',
            'genus',
            'subgenus',
            'species',
            'subspecies',
            'aphia_id',
        ])

        def collect_localizations(items):
            return [item for item in items]

        def first_if_all_same(series):
            return series.iloc[0] if len(series.unique()) == 1 else f'Non-uniform values across dots: {series.unique()}'.replace("'", '"')

        localization_df = localization_df.groupby([
            'media_id',
            'frame',
            'scientific_name',
            'tentative_id',
            'morphospecies',
            'upon',
            'type',
        ], dropna=False).agg({
            'elemental_id': 'first',
            'section_id': 'first',
            'timestamp': 'first',
            'camera_seafloor_arrival': 'first',
            'animal_arrival': 'first',
            'all_localizations': collect_localizations,
            'count': 'sum',
            'attracted': first_if_all_same,
            'size': first_if_all_same,
            'categorical_abundance': first_if_all_same,
            'identification_remarks': first_if_all_same,
            'identified_by': first_if_all_same,
            'notes': first_if_all_same,
            'qualifier': first_if_all_same,
            'reason': first_if_all_same,
            'good_image': 'first',
            'video_sequence_name': 'first',
            'annotator': 'first',
            'frame_url': 'first',
            'problems': 'first',
            'lat': 'first',
            'long': 'first',
            'depth_m': 'first',
            'do_temp_c': 'first',
            'do_concentration_salin_comp_mol_L': 'first',
            'bait_type': 'first',
            'primary_substrate': 'first',
            'secondary_substrate': 'first',
            'bedforms': 'first',
            'relief': 'first',
            'substrate_notes': 'first',
            'deployment_notes': 'first',
            'phylum': 'first',
            'class': 'first',
            'subclass': 'first',
            'order': 'first',
            'suborder': 'first',
            'family': 'first',
            'subfamily': 'first',
            'genus': 'first',
            'subgenus': 'first',
            'species': 'first',
            'subspecies': 'first',
            'aphia_id': 'first',
        }).reset_index()

        localization_df = localization_df.sort_values(by=[
            'phylum',
            'class',
            'subclass',
            'order',
            'suborder',
            'family',
            'subfamily',
            'genus',
            'species',
            'scientific_name',
            'tentative_id',
            'media_id',
            'frame',
        ])

        def is_populated(val):
            if isinstance(val, (list, pd.Series)):
                return pd.notnull(val).all()
            return pd.notnull(val)

        for index, row in localization_df.iterrows():
            record = {
                'observation_uuid': row['elemental_id'],
                'timestamp': row['timestamp'],
                'camera_seafloor_arrival': row['camera_seafloor_arrival'],
                'animal_arrival': row['animal_arrival'],
                'all_localizations': row['all_localizations'],
                'media_id': row['media_id'],
                'frame': row['frame'],
                'frame_url': row['frame_url'],
                'annotator': row['annotator'],
                'type': row['type'],
                'scientific_name': row['scientific_name'] if row['scientific_name'] != '' else '--',
                'section_id': row['section_id'],
                'video_sequence_name': row['video_sequence_name'],
                'count': row['count'],
                'attracted': row['attracted'],
                'upon': row['upon'],
                'size': row['size'],
                'categorical_abundance': row['categorical_abundance'],
                'identification_remarks': row['identification_remarks'],
                'identified_by': row['identified_by'],
                'notes': row['notes'],
                'qualifier': row['qualifier'],
                'reason': row['reason'],
                'tentative_id': row['tentative_id'],
                'tentative_id_phylogeny': self._get_tentative_id_phylogeny(row['tentative_id'], no_match_records),
                'morphospecies': row['morphospecies'],
                'good_image': row['good_image'],
                'problems': row['problems'],
                'lat': row['lat'],
                'long': row['long'],
                'depth_m': row['depth_m'],
                'do_temp_c': row['do_temp_c'],
                'do_concentration_salin_comp_mol_L': row['do_concentration_salin_comp_mol_L'],
                'bait_type': row['bait_type'],
                'primary_substrate': row['primary_substrate'],
                'secondary_substrate': row['secondary_substrate'],
                'bedforms': row['bedforms'],
                'relief': row['relief'],
                'substrate_notes': row['substrate_notes'],
                'deployment_notes': row['deployment_notes'],
                'phylum': row['phylum'],
                'class': row['class'],
                'subclass': row['subclass'],
                'order': row['order'],
                'suborder': row['suborder'],
                'family': row['family'],
                'subfamily': row['subfamily'],
                'genus': row['genus'],
                'subgenus': row['subgenus'],
                'species': row['species'],
                'subspecies': row['subspecies'],
                'aphia_id': row['aphia_id'],
            }
            self.final_records.append({key: val for key, val in record.items() if is_populated(val)})
        self.phylogeny.save()
        print('Done!')

    def _get_tentative_id_phylogeny(self, tentative_id: Optional[str], no_match_records: set) -> Optional[dict]:
        """
        Returns the phylogeny for a tentative ID, or None if it's blank or has no match in WoRMS (e.g. free text values).
        """
        if pd.isna(tentative_id) or tentative_id in ['--', '-', '']:
            return None
        # cached phylogeny without an aphia_id came from VARS, so fetch it again from WoRMS
        if 'aphia_id' not in self.phylogeny.data.get(tentative_id, {}) and tentative_id not in no_match_records:
            self.phylogeny.fetch_worms(tentative_id)
            if 'aphia_id' not in self.phylogeny.data.get(tentative_id, {}):
                no_match_records.add(tentative_id)
        phylogeny = self.phylogeny.data.get(tentative_id)
        if not phylogeny:
            return None
        # split to account for worms 'Phylum (Division)' case
        return {rank.split(' ')[0]: name for rank, name in phylogeny.items()}

    def _get_annotator_name(self, user_id: int) -> str:
        if 'tator_usernames' not in session.keys():
            session['tator_usernames'] = {}
        if user_id not in session['tator_usernames']:
            print(f'Fetching annotator name for user ID {user_id} from Tator...')
            res_json = self.tator_client.get_user(user_id)
            if 'first_name' not in res_json:
                print(f'{TERM_RED}Error fetching annotator name for user ID {user_id}{TERM_NORMAL}')
                return f'Unknown annotator (#{user_id})'
            annotator_name = f'{res_json["first_name"]} {res_json["last_name"]}'
            print(f'Annotator name for user ID {user_id} is "{annotator_name}"')
            session['tator_usernames'][user_id] = annotator_name
            session.modified = True
        return session['tator_usernames'][user_id]

    def _get_media_id_map(self) -> dict:
        print('Fetching media ID map...', end='')
        sys.stdout.flush()
        if self.media_list:
            media_id_map = {int(media['id']): media for media in self.media_list}
        else:
            media_list = self.tator_client.get_medias_for_sections(
                project_id=self.project_id,
                section_ids=[int(section.section_id) for section in self.sections],
            )
            media_id_map = {int(media['id']): media for media in media_list}
        print('fetched!')
        return media_id_map

    @staticmethod
    def _load_substrates(localization_dict: dict, substrate_dict: dict):
        localization_dict['primary_substrate'] = substrate_dict.get(TatorSubstrateAttribute.PRIMARY_SUBSTRATE)
        localization_dict['secondary_substrate'] = substrate_dict.get(TatorSubstrateAttribute.SECONDARY_SUBSTRATE)
        localization_dict['bedforms'] = substrate_dict.get(TatorSubstrateAttribute.BEDFORMS)
        localization_dict['relief'] = substrate_dict.get(TatorSubstrateAttribute.RELIEF)
        localization_dict['substrate_notes'] = substrate_dict.get(TatorSubstrateAttribute.SUBSTRATE_NOTES)
        localization_dict['deployment_notes'] = substrate_dict.get(TatorSubstrateAttribute.DEPLOYMENT_NOTES)

    @staticmethod
    def _get_substrate_for_frame(substrate_entries: list[dict], localization: dict) -> dict:
        """
        Returns the substrate state at the given frame, or None if there is no substrate state at or before that frame.
        """
        current_substrate = None
        for substrate in substrate_entries:
            if substrate['frame'] > localization['frame']:
                break
            current_substrate = substrate
        if current_substrate is None:
            print(f'{TERM_YELLOW}No substrate state found for "{localization["scientific_name"]}" '
                  f'(media ID {localization["media_id"]}){TERM_NORMAL}')
        return current_substrate


class Section:
    def __init__(self, section_id: str, tator_rest_client: TatorRestClient):
        section_data = tator_rest_client.get_section_by_id(int(section_id))
        self.section_id = section_id
        self.deployment_name = section_data['name']
        self.expedition_name = section_data['path'].split('.')[0]
        self.localizations = []
        self.bottom_time = None
