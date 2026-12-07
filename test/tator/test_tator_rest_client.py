from unittest.mock import patch

import pytest
import requests

from application.tator.tator_rest_client import DEFAULT_TIMEOUT, TatorRestClient
from application.tator.tator_type import TatorStateType

TATOR_URL = 'https://whats.tator.precious'
TOKEN = 'test-token'


class MockResponse:
    def __init__(self, status_code=200, json_data=None, content=b''):
        self.status_code = status_code
        self._json_data = json_data if json_data is not None else {}
        self.content = content

    def json(self):
        return self._json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError()


def mocked_requests_get(*args, **kwargs):
    url = kwargs.get('url')
    if url == f'{TATOR_URL}/rest/Localizations/1?section=123':
        return MockResponse(json_data=[{'id': 1}, {'id': 2}])
    if url == f'{TATOR_URL}/rest/Localizations/1?media_id=10,20':
        return MockResponse(json_data=[{'id': 3}])
    if url == f'{TATOR_URL}/rest/Localizations/1?multi_section=10,11&type=49':
        return MockResponse(json_data=[{'id': 4}])
    if url == f'{TATOR_URL}/rest/Section/123':
        return MockResponse(json_data={'id': 123, 'name': 'Test Section'})
    if url == f'{TATOR_URL}/rest/Sections/1':
        return MockResponse(json_data=[{'id': 10, 'name': 'Deploy 10'}, {'id': 11, 'name': 'Deploy 11'}])
    if url == f'{TATOR_URL}/rest/Medias/1?multi_section=123':
        return MockResponse(json_data=[{'id': 10}, {'id': 20}])
    if url == f'{TATOR_URL}/rest/LocalizationCount/1?multi_section=10,11':
        return MockResponse(json_data=42)
    if url == f'{TATOR_URL}/rest/LocalizationCount/1?media_id=9001,9002':
        return MockResponse(json_data=7)
    if url == f'{TATOR_URL}/rest/LocalizationCount/1?multi_section=10,11&type=49&attribute=Categorical%20Abundance::20-49':
        return MockResponse(json_data=3)
    if url == f'{TATOR_URL}/rest/LocalizationCount/1?multi_section=10,11&type=49&attribute=Categorical%20Abundance::1000%2B':
        return MockResponse(json_data=1)
    if url == f'{TATOR_URL}/rest/Media/10':
        return MockResponse(json_data={'id': 10, 'name': 'test_media'})
    if url == f'{TATOR_URL}/rest/States/1?media_id=10,20':
        return MockResponse(json_data=[
            {'type': TatorStateType.SUBSTRATE, 'media': [10], 'frame': 90, 'attributes': {'Relief': 'Low / moderate: Low (<1m)', 'timestamp': '00:03'}},
            {'type': TatorStateType.SUBSTRATE, 'media': [10], 'frame': 30, 'attributes': {'Relief': 'Flat'}},
            {'type': TatorStateType.SUB_MODE,  'media': [10], 'frame': 60, 'attributes': {'Mode': 'Exploratory'}},
            {'type': TatorStateType.SUBSTRATE, 'media': [20], 'frame': 50, 'attributes': {'Relief': 'Flat'}},
        ])
    if url == f'{TATOR_URL}/rest/User/42':
        return MockResponse(json_data={'id': 42, 'username': 'testuser'})
    if url == f'{TATOR_URL}/rest/GetFrame/10':
        return MockResponse(content=b'fake-frame-bytes')
    if url == f'{TATOR_URL}/rest/LocalizationGraphic/99':
        return MockResponse(content=b'fake-graphic-bytes')
    return MockResponse(status_code=404)


def mocked_requests_post(*args, **kwargs):
    url = kwargs.get('url')
    if url == f'{TATOR_URL}/rest/Token':
        if kwargs.get('json', {}).get('username') == 'testuser':
            return MockResponse(json_data={'token': 'my-token'})
        return MockResponse(status_code=401)
    return MockResponse(status_code=404)


class TestTatorRestClient:
    def test_init(self):
        client = TatorRestClient(TATOR_URL, TOKEN)
        assert client.base_url == TATOR_URL
        assert client._headers == {
            'Content-Type': 'application/json',
            'Authorization': f'Token {TOKEN}',
        }

    def test_session_retries_on_5xx_status_and_connection_errors(self):
        client = TatorRestClient(TATOR_URL, TOKEN)
        retry = client._session.get_adapter(TATOR_URL).max_retries
        assert retry.total == 3
        assert retry.status == 3
        assert retry.connect == 3
        assert retry.read == 3
        assert set(retry.status_forcelist) == {500, 502, 503, 504}

    @patch('requests.Session.get', return_value=MockResponse(json_data={'id': 42, 'username': 'testuser'}))
    def test_requests_pass_default_timeout(self, mock_get):
        client = TatorRestClient(TATOR_URL, TOKEN)
        client.get_user(42)
        assert mock_get.call_args.kwargs['timeout'] == DEFAULT_TIMEOUT

    @patch('requests.Session.post', return_value=MockResponse(json_data={'token': 'my-token'}))
    def test_login_passes_default_timeout(self, mock_post):
        TatorRestClient.login(TATOR_URL, 'testuser', 'password')
        assert mock_post.call_args.kwargs['timeout'] == DEFAULT_TIMEOUT

    @patch('requests.Session.post', side_effect=mocked_requests_post)
    def test_login(self, _):
        token = TatorRestClient.login(TATOR_URL, 'testuser', 'password')
        assert token == 'my-token'

    @patch('requests.Session.post', side_effect=mocked_requests_post)
    def test_login_invalid_credentials(self, _):
        with pytest.raises(requests.exceptions.HTTPError):
            TatorRestClient.login(TATOR_URL, 'baduser', 'badpass')

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_localizations_by_section(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_localizations(project_id=1, section_id=123)
        assert result == [{'id': 1}, {'id': 2}]

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_localizations_by_media_id(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_localizations(project_id=1, media_ids=[10, 20])
        assert result == [{'id': 3}]

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_localizations_by_sections(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_localizations(project_id=1, section_ids=[10, 11], localization_type=49)
        assert result == [{'id': 4}]

    def test_get_localizations_no_args_raises(self):
        client = TatorRestClient(TATOR_URL, TOKEN)
        with pytest.raises(ValueError):
            client.get_localizations(project_id=1)

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_section_by_id(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_section_by_id(123)
        assert result == {'id': 123, 'name': 'Test Section'}

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_sections(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_sections(project_id=1)
        assert result == [{'id': 10, 'name': 'Deploy 10'}, {'id': 11, 'name': 'Deploy 11'}]

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_medias_for_sections(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_medias_for_sections(project_id=1, section_ids=[123])
        assert result == [{'id': 10}, {'id': 20}]

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_localization_count(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_localization_count(project_id=1, section_ids=[10, 11])
        assert result == 42

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_localization_count_by_media_ids(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_localization_count(project_id=1, media_ids=[9001, 9002])
        assert result == 7

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_localization_count_filters_by_type_and_attribute(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        bucket = client.get_localization_count(
            project_id=1,
            section_ids=[10, 11],
            localization_type=49,
            attribute='Categorical Abundance::20-49',
        )
        thousand = client.get_localization_count(
            project_id=1,
            section_ids=[10, 11],
            localization_type=49,
            attribute='Categorical Abundance::1000+',
        )
        assert bucket == 3
        assert thousand == 1

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_media_by_id(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_media_by_id(10)
        assert result == {'id': 10, 'name': 'test_media'}

    @patch('requests.Session.patch', return_value=MockResponse(json_data={'message': 'Media 10 successfully updated!'}))
    def test_update_media_attributes_sends_only_the_given_attributes(self, mock_patch):
        client = TatorRestClient(TATOR_URL, TOKEN)
        client.update_media_attributes(10, {'Seafloor Image': '120'})
        mock_patch.assert_called_once_with(
            url=f'{TATOR_URL}/rest/Media/10',
            headers=client._headers,
            json={'attributes': {'Seafloor Image': '120'}},
            timeout=DEFAULT_TIMEOUT,
        )

    @patch('requests.Session.patch', return_value=MockResponse(status_code=403))
    def test_update_media_attributes_raises_on_error(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        with pytest.raises(requests.exceptions.HTTPError):
            client.update_media_attributes(10, {'Seafloor Image': '120'})

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_substrates_groups_and_sorts_by_timestamp(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        media_list = [
            {'id': 10, 'fps': 30.0},
            {'id': 20, 'fps': 25.0},
        ]
        result = client.get_substrates(project_id=1, media_list=media_list)
        media_10 = next(r for r in result if r['media_id'] == 10)
        media_20 = next(r for r in result if r['media_id'] == 20)
        # substrates for media 10 should be sorted by timestamp
        assert media_10['substrates'] == [
            {'Relief': 'Flat', 'timestamp': '00:01', 'frame': 30},
            {'Relief': 'Low / moderate: Low (<1m)', 'timestamp': '00:03', 'frame': 90},
        ]
        assert media_20['substrates'] == [
            {'Relief': 'Flat', 'timestamp': '00:02', 'frame': 50},
        ]

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_user(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_user(42)
        assert result == {'id': 42, 'username': 'testuser'}

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_frame(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_frame(media_id=10)
        assert result == b'fake-frame-bytes'

    @patch('requests.Session.get', side_effect=mocked_requests_get)
    def test_get_localization_graphic(self, _):
        client = TatorRestClient(TATOR_URL, TOKEN)
        result = client.get_localization_graphic(localization_id=99)
        assert result == b'fake-graphic-bytes'

    def test_format_timestamp_zero(self):
        assert TatorRestClient._format_timestamp(0) == '00:00'

    def test_format_timestamp_minutes_and_seconds(self):
        assert TatorRestClient._format_timestamp(90) == '01:30'

    def test_format_timestamp_rounds(self):
        assert TatorRestClient._format_timestamp(61.4) == '01:01'
