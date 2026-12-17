from unittest.mock import patch

import pytest
import requests

from application.qaqc.tator.util import get_responding_reviewers


def make_response(body, status_code=200):
    response = requests.Response()
    response.status_code = status_code
    response.json = lambda: body
    return response


def make_comment(*reviewer_comments, uuid='abc'):
    return {'uuid': uuid, 'reviewer_comments': list(reviewer_comments)}


@pytest.fixture(autouse=True)
def app_context(app):
    with app.app_context():
        yield


class TestGetRespondingReviewers:

    def test_returns_unique_reviewers_who_responded(self):
        comments = [
            make_comment({'reviewer': 'Jeff', 'comment': 'probably chordata'}, {'reviewer': 'Tomio', 'comment': ''}),
            make_comment({'reviewer': 'Jeff', 'comment': 'no!'}),
            make_comment({'reviewer': 'Astrid', 'comment': '', 'id_consensus': 'agree'}),
        ]
        with patch('requests.get', return_value=make_response(comments)):
            assert get_responding_reviewers(['PLW_dscm_03']) == ['Astrid', 'Jeff']

    def test_sorts_by_last_name_then_first_name(self):
        names = ['Tomio Iwamoto', 'David Smith', 'Jeff Drazen', 'Anna Smith']
        comments = [make_comment({'reviewer': name, 'comment': 'yes'}) for name in names]
        with patch('requests.get', return_value=make_response(comments)):
            assert get_responding_reviewers(['PLW_dscm_03']) == [
                'Jeff Drazen', 'Tomio Iwamoto', 'Anna Smith', 'David Smith',
            ]

    @pytest.mark.parametrize('reviewer_comment', [
        {'reviewer': 'Tomio', 'comment': ''},
        {'reviewer': 'Tomio'},
        {'reviewer': 'Tomio', 'comment': 'Skipped'},
        {'reviewer': 'Tomio', 'comment': '', 'favorite': True},
    ])
    def test_excludes_reviewers_who_have_not_responded(self, reviewer_comment):
        with patch('requests.get', return_value=make_response([make_comment(reviewer_comment)])):
            assert get_responding_reviewers(['PLW_dscm_03']) == []

    def test_only_counts_responses_to_given_observation_uuids(self):
        comments = [
            make_comment({'reviewer': 'Jeff', 'comment': 'yes'}, uuid='transect'),
            make_comment({'reviewer': 'Tomio', 'comment': 'yes'}, uuid='exploratory'),
        ]
        with patch('requests.get', return_value=make_response(comments)):
            assert get_responding_reviewers(['X_sub_01'], observation_uuids={'transect'}) == ['Jeff']
            assert get_responding_reviewers(['X_sub_01'], observation_uuids=set()) == []

    def test_requests_all_deployments_with_underscores(self):
        with patch('requests.get', return_value=make_response([])) as mock_get:
            get_responding_reviewers(['PLW_dscm_03', 'DOEX0087_NIU-dscm-02'])

        mock_get.assert_called_once()
        assert mock_get.call_args.kwargs['url'].endswith('/comment')
        assert mock_get.call_args.kwargs['params'] == {'sequence': ['PLW_dscm_03', 'DOEX0087_NIU_dscm_02']}

    def test_returns_empty_list_if_review_server_is_unreachable(self):
        with patch('requests.get', side_effect=requests.exceptions.ConnectionError('oh no!')):
            assert get_responding_reviewers(['PLW_dscm_03']) == []

    def test_returns_empty_list_on_error_status(self):
        with patch('requests.get', return_value=make_response({'error': 'Unauthorized'}, status_code=401)):
            assert get_responding_reviewers(['PLW_dscm_03']) == []
