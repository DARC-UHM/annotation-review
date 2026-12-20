import json
import requests
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd
import numpy as np
from json import JSONDecodeError

from flask import current_app

from application.util.functions import format_annotator, parse_datetime
from application.util.constants import TERM_RED, TERM_NORMAL
from application.util.phylogeny_cache import PhylogenyCache
from application.tator.tator_rest_client import TatorRestClient
from application.tator.tator_attribute import TatorLocalizationAttribute


class CommentProcessor:
    """
    Fetches annotation information from the VARS db on HURLSTOR and Tator given a dict of comments (key = uuid). Merges
    fetched annotations with the data in the comment dict into an array of dicts (self.annotations).
    """
    def __init__(self, comments: dict, annosaurus_url: str, vars_kb_url: str, tator_url: str, tator_token: str = None):
        self.comments = comments
        self.annosaurus_url = annosaurus_url
        self.vars_kb_url = vars_kb_url
        self.tator_client = TatorRestClient(tator_url, tator_token) if tator_token else None
        self.distilled_records = []
        self.missing_records = []
        self.no_match_records = set()
        self.phylogeny = PhylogenyCache()
        self.load_comments()

    def load_comments(self):
        formatted_comments = []

        print(f'Processing {len(self.comments)} comments...', end='')
        sys.stdout.flush()

        # get all tator localizations
        media_ids = set()
        localizations = []
        if self.tator_client:
            for comment in self.comments:
                if 'all_localizations' in self.comments[comment].keys() and self.comments[comment]['all_localizations'] is not None:
                    # get the media id from the video url (not stored as its own field)
                    media_id = self.comments[comment]['video_url'].split('/')[-1].split('&')[0]
                    media_ids.add(int(media_id))
            for i in range(0, len(media_ids), 300):
                chunk = list(media_ids)[i:i + 300]
                localizations += self.tator_client.get_localizations(current_app.config.get('TATOR_PROJECT_ID'), media_ids=chunk)

        # fetch all VARS annotations in parallel
        vars_uuids = [comment for comment in self.comments if self.is_vars_annotation(comment)]
        vars_annotations = {}

        with ThreadPoolExecutor(max_workers=20) as executor:
            futures = {executor.submit(self.fetch_vars_annotation, uuid): uuid for uuid in vars_uuids}
            for future in as_completed(futures):
                uuid, annotation = future.result()
                vars_annotations[uuid] = annotation

        # add formatted comments to list
        for comment in self.comments:
            concept_name = None
            comment_dict = {
                'observation_uuid': comment,
                'image_url': self.comments[comment].get('image_url'),
                'video_url': self.comments[comment].get('video_url'),
                'video_sequence_name': self.comments[comment]['sequence'],
            }

            if 'all_localizations' not in self.comments[comment].keys()\
                    or self.comments[comment]['all_localizations'] is None\
                    or self.comments[comment]['all_localizations'] == '':
                # vars annotation
                guide_photo = None
                upon = None
                identity_certainty = None
                identity_reference = None
                depth = None
                vars_comment = None
                annotation = vars_annotations.get(comment)
                try:
                    concept_name = annotation['concept']
                except (TypeError, KeyError):
                    problem_comment = self.comments[comment]
                    print(f'{TERM_RED}ERROR: Could not find annotation with UUID {comment} in VARS ({problem_comment["sequence"]}, {problem_comment["timestamp"]}){TERM_NORMAL}')
                    self.missing_records.append(problem_comment)
                    continue
                if annotation.get('associations'):
                    for association in annotation['associations']:
                        if association['link_name'] == 'identity-certainty':
                            identity_certainty = association['link_value']
                        elif association['link_name'] == 'identity-reference':
                            identity_reference = association['link_value']
                        elif association['link_name'] == 'guide-photo':
                            guide_photo = association['to_concept']
                        elif association['link_name'] == 'upon':
                            upon = association['to_concept']
                        elif association['link_name'] == 'comment':
                            vars_comment = association['link_value']
                if annotation.get('ancillary_data'):
                    # get ctd
                    for ancillary_data in annotation['ancillary_data']:
                        if ancillary_data == 'depth_meters':
                            depth = annotation['ancillary_data']['depth_meters']
                comment_dict['concept'] = concept_name
                comment_dict['recorded_timestamp'] = parse_datetime(annotation['recorded_timestamp']).strftime('%d %b %y %H:%M:%S UTC') if 'recorded_timestamp' in annotation.keys() else None
                comment_dict['annotator'] = format_annotator(annotation['observer']) if 'observer' in annotation.keys() else self.comments[comment]['annotator']
                comment_dict['associations'] = annotation.get('associations')
                comment_dict['identity_reference'] = identity_reference
                comment_dict['guide-photo'] = guide_photo
                comment_dict['upon'] = upon
                comment_dict['identity_certainty'] = identity_certainty
                comment_dict['depth'] = round(depth) if depth else None
                comment_dict['comment'] = vars_comment
            else:
                # tator annotation
                if self.tator_client:
                    annotation = next((loco for loco in localizations if loco['elemental_id'] == comment), None)
                    if annotation is None:
                        problem_comment = self.comments[comment]
                        problem_comment['timestamp'] = 'No timestamp available'
                        print(f'{TERM_RED}ERROR: Could not find annotation with UUID {comment} in Tator ({problem_comment["sequence"]}, {problem_comment["timestamp"]}){TERM_NORMAL}')
                        self.missing_records.append(problem_comment)
                        continue
                    elif annotation['variant_deleted']:
                        problem_comment = self.comments[comment]
                        problem_comment['timestamp'] = f'Media ID: {annotation["media"]}, Frame: {annotation["frame"]}'
                        print(f'{TERM_RED}ERROR: Could not find annotation with UUID {comment} in Tator ({problem_comment["sequence"]}, {problem_comment["timestamp"]}){TERM_NORMAL}')
                        self.missing_records.append(problem_comment)
                        continue
                    if annotation['attributes'].get(TatorLocalizationAttribute.GOOD_IMAGE):
                        comment_dict['good_image'] = True
                    else:
                        comment_dict['good_image'] = False
                    concept_name = annotation['attributes'].get(TatorLocalizationAttribute.SCIENTIFIC_NAME)
                    comment_dict['all_localizations'] = json.loads(self.comments[comment].get('all_localizations'))
                    comment_dict['scientific_name'] = concept_name
                    comment_dict['media_id'] = annotation['media']
                    comment_dict['frame'] = annotation['frame']
                    # section id and type are needed to add the record to image references
                    comment_dict['section_id'] = self.comments[comment].get('section_id')
                    comment_dict['type'] = annotation['type']
                    comment_dict['recorded_timestamp'] = parse_datetime(annotation['recorded_timestamp']).strftime('%d %b %y %H:%M:%S UTC') if 'recorded_timestamp' in annotation.keys() else None
                    comment_dict['annotator'] = format_annotator(annotation['observer']) if 'observer' in annotation.keys() else self.comments[comment]['annotator']
                    if annotation.get('attributes'):
                        comment_dict['attracted'] = annotation['attributes'].get(TatorLocalizationAttribute.ATTRACTED)
                        comment_dict['upon'] = annotation['attributes'].get(TatorLocalizationAttribute.UPON)
                        comment_dict['frame_url'] = f'/tator/frame/{annotation["media"]}/{annotation["frame"]}'
                        comment_dict['categorical_abundance'] = annotation['attributes'].get(TatorLocalizationAttribute.CATEGORICAL_ABUNDANCE)
                        comment_dict['identification_remarks'] = annotation['attributes'].get(TatorLocalizationAttribute.IDENTIFICATION_REMARKS)
                        comment_dict['morphospecies'] = annotation['attributes'].get(TatorLocalizationAttribute.MORPHOSPECIES)
                        comment_dict['identified_by'] = annotation['attributes'].get(TatorLocalizationAttribute.IDENTIFIED_BY)
                        comment_dict['notes'] = annotation['attributes'].get(TatorLocalizationAttribute.NOTES)
                        comment_dict['qualifier'] = annotation['attributes'].get(TatorLocalizationAttribute.QUALIFIER)
                        comment_dict['reason'] = annotation['attributes'].get(TatorLocalizationAttribute.REASON)
                        comment_dict['tentative_id'] = annotation['attributes'].get(TatorLocalizationAttribute.TENTATIVE_ID)
                else:
                    comment_dict['all_localizations'] = [{}]
            if concept_name and concept_name not in self.phylogeny.data and concept_name not in self.no_match_records:
                self.phylogeny.fetch_worms(concept_name)
            if concept_name in self.phylogeny.data:
                for key in self.phylogeny.data[concept_name].keys():
                    # split to account for worms 'Phylum (Division)' case
                    comment_dict[key.split(' ')[0]] = self.phylogeny.data[concept_name][key]
            formatted_comments.append(comment_dict)

        # add to dataframe for sorting
        annotation_df = pd.DataFrame(formatted_comments, columns=[
            'observation_uuid',
            'concept',
            'scientific_name',
            'associations',
            'all_localizations',
            'attracted',
            'categorical_abundance',
            'identification_remarks',
            'identified_by',
            'notes',
            'qualifier',
            'reason',
            'morphospecies',
            'tentative_id',
            'identity_certainty',
            'identity_reference',
            'guide_photo',
            'good_image',
            'media_id',
            'frame',
            'section_id',
            'type',
            'comment',
            'image_url',
            'frame_url',
            'video_url',
            'upon',
            'recorded_timestamp',
            'video_sequence_name',
            'annotator',
            'depth',
            'phylum',
            'subphylum',
            'superclass',
            'class',
            'subclass',
            'superorder',
            'order',
            'suborder',
            'infraorder',
            'superfamily',
            'family',
            'subfamily',
            'genus',
            'species'
        ])
        annotation_df = annotation_df.sort_values(by=[
            'phylum',
            'subphylum',
            'superclass',
            'class',
            'subclass',
            'superorder',
            'order',
            'suborder',
            'infraorder',
            'superfamily',
            'family',
            'subfamily',
            'genus',
            'species',
            'concept',
            'identity_reference',
            'identity_certainty',
            'recorded_timestamp'
        ])
        annotation_df = annotation_df.replace({pd.NA: None, np.nan: None})
        temp_record_list = annotation_df.to_dict(orient='records')
        for record in temp_record_list:
            anno_dict = {}
            for key, value in record.items():
                if value is not None:
                    anno_dict[key] = value
            self.distilled_records.append(anno_dict)
        print('processed!')
        self.phylogeny.save()

    def is_vars_annotation(self, comment):
        return self.comments[comment].get('all_localizations') in (None, '')

    def fetch_vars_annotation(self, uuid):
        res = requests.get(url=f'{self.annosaurus_url}/annotations/{uuid}')
        try:
            print(f'Fetched VARS annotation {uuid}')
            return uuid, res.json()
        except JSONDecodeError:
            return uuid, None
