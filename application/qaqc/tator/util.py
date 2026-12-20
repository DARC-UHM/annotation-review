import json
from typing import Optional

import tator
import requests
from flask import current_app, flash, redirect, session

from application.util.constants import TERM_NORMAL, TERM_RED
from application.tator.tator_attribute import CATEGORICAL_ABUNDANCE_COUNTS, TatorLocalizationAttribute


def init_tator_api():
    if 'tator_token' not in session:
        flash('Please log in to Tator', 'info')
        return None, redirect('/')
    try:
        api = tator.get_api(
            host=current_app.config.get('TATOR_URL'),
            token=session['tator_token'],
        )
        return api, None
    except tator.exceptions.ApiException as e:
        flash(json.loads(e.body)['message'], 'danger')
        return None, redirect('/')


def get_counts(tator_client, project_id: int, section_ids: list[int], dot_type: int, media_ids: list[int] = None) -> tuple[int, int]:
    """Checklist totals: every localization, and the individual total for the given dot type."""
    if media_ids:
        localization_count = tator_client.get_localization_count(project_id, media_ids=media_ids)
    else:
        localization_count = tator_client.get_localization_count(project_id, section_ids)
    individual_count = _get_individual_count(tator_client, project_id, section_ids, dot_type, media_ids=media_ids)
    return localization_count, individual_count

def _get_individual_count(tator_client, project_id: int, section_ids: list[int], dot_type: int, media_ids: list[int] = None) -> int:
    """Checklist individual total: each dot counts as the estimate for its categorical abundance, or as 1 if it has none."""
    if media_ids:
        localizations = []
        for i in range(0, len(media_ids), 50):
            localizations += tator_client.get_localizations(
                project_id,
                media_ids=media_ids[i:i + 50],
                localization_type=dot_type,
            )
    else:
        localizations = tator_client.get_localizations(project_id, section_ids=section_ids, localization_type=dot_type)
    total = 0
    for localization in localizations:
        abundance = localization.get('attributes', {}).get(TatorLocalizationAttribute.CATEGORICAL_ABUNDANCE)
        total += CATEGORICAL_ABUNDANCE_COUNTS.get(abundance, 1)
    return total

# TODO - either update review server to allow batch requests by sequence, or use threading to make this faster
def get_comments_and_image_refs(deployment_names: list[str]) -> tuple[dict, dict]:
    comments = {}
    image_refs = {}
    try:
        for deployment in deployment_names:
            print(f'Getting comments for deployment {deployment}...')
            comment_res = requests.get(
                url=f'{current_app.config.get("DARC_REVIEW_URL")}/comment?sequence={deployment}',
                headers=current_app.config.get('DARC_REVIEW_HEADERS'),
            )
            if comment_res.status_code != 200:
                raise requests.exceptions.ConnectionError
            comments |= {comment['uuid']: comment for comment in comment_res.json()}
        image_ref_res = requests.get(f'{current_app.config.get("DARC_REVIEW_URL")}/image-reference/quick')
        if image_ref_res.status_code != 200:
            raise requests.exceptions.ConnectionError
        image_refs = image_ref_res.json()
    except requests.exceptions.ConnectionError:
        print('\nERROR: unable to connect to external review server\n')
    return comments, image_refs


def get_responding_reviewers(deployment_names: list[str], observation_uuids: Optional[set[str]] = None) -> list[str]:
    """
    Returns the names of the external reviewers who left a comment or an ID consensus on at least one image
    from the given deployments. Reviewers who were assigned images but haven't responded or who skipped all of
    them are not included. Returns an empty list if the external review server can't be reached.

    :param deployment_names: Names of the deployments to get reviewers for.
    :param observation_uuids: If given, only count responses to these localizations (elemental IDs).
    """
    try:
        res = requests.get(
            url=f'{current_app.config.get("DARC_REVIEW_URL")}/comment',
            # the review server replaces hyphens with underscores when it saves a Tator comment, e.g. comments for
            # DOEX0087_NIU-dscm-02 are saved under DOEX0087_NIU_dscm_02
            params={'sequence': [name.replace('-', '_') for name in deployment_names]},
            headers=current_app.config.get('DARC_REVIEW_HEADERS'),
        )
        res.raise_for_status()
    except requests.exceptions.RequestException as e:
        print(f'{TERM_RED}ERROR: Unable to get reviewers from external review server:{TERM_NORMAL} {e}')
        return []
    reviewers = set()
    for comment in res.json():
        if observation_uuids is not None and comment['uuid'] not in observation_uuids:
            continue
        for reviewer_comment in comment['reviewer_comments']:
            # the comment is blank until the reviewer responds, and is set to "Skipped" if they skip the image
            has_comment = reviewer_comment.get('comment') not in (None, '', 'Skipped')
            if has_comment or reviewer_comment.get('id_consensus'):
                reviewers.add(reviewer_comment['reviewer'])
    return sorted(reviewers, key=lambda name: (name.split()[-1].lower(), name.lower()))  # (last name, full name)
