import json
from unittest.mock import patch

import pytest

from application.image_review.external_review.comment_processor import CommentProcessor
from application.tator.tator_rest_client import TatorRestClient
from application.tator.tator_type import TatorLocalizationType

ELEMENTAL_ID = 'abc-123'


def _tator_comment():
    return {
        ELEMENTAL_ID: {
            'uuid': ELEMENTAL_ID,
            'sequence': 'TST_2026_dscm_01',
            'video_url': 'https://cloud.tator.io/26/annotation/100',
            'image_url': None,
            'annotator': 'Test Annotator',
            'all_localizations': json.dumps([{'id': 1, 'type': TatorLocalizationType.SUB_BOX, 'points': [0.1, 0.2], 'dimensions': [0.3, 0.4]}]),
            'section_id': 123,
        },
    }


def _localization():
    return {
        'elemental_id': ELEMENTAL_ID,
        'variant_deleted': False,
        'media': 100,
        'frame': 5,
        'type': TatorLocalizationType.SUB_BOX,
        'attributes': {'Scientific Name': 'Paralomis arae', 'Upon': 'sed'},
    }


@pytest.mark.usefixtures('mock_phylogeny_cache')
class TestExternalReviewCommentProcessor:
    @pytest.fixture(autouse=True)
    def _app_context(self, app):
        with app.app_context(), \
                patch.object(TatorRestClient, 'get_localizations', return_value=[_localization()]), \
                patch('application.util.phylogeny_cache.PhylogenyCache.fetch_worms', return_value=False):
            yield

    def test_tator_record_has_the_fields_needed_to_add_it_to_image_references(self):
        processor = CommentProcessor(_tator_comment(), '', '', 'https://cloud.tator.io', tator_token='token')

        record = processor.distilled_records[0]
        assert record['section_id'] == 123
        assert record['type'] == TatorLocalizationType.SUB_BOX
        assert record['media_id'] == 100
        assert record['frame'] == 5

    def test_tator_record_includes_upon(self):
        processor = CommentProcessor(_tator_comment(), '', '', 'https://cloud.tator.io', tator_token='token')

        assert processor.distilled_records[0]['upon'] == 'sed'
