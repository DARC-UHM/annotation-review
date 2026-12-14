from unittest.mock import MagicMock, patch

import pytest
import requests


def _media(media_id, section_id, seafloor_image):
    return {
        'id': media_id,
        'name': f'clip-{media_id}',
        'primary_section': section_id,
        'attributes': {'Seafloor Image': seafloor_image},
    }


@pytest.mark.usefixtures('mock_phylogeny_cache')
class TestDropcamSeafloorImagesCheck:
    @patch('application.tator.tator_localization_processor.TatorRestClient')
    @patch('application.qaqc.tator.dropcam.routes.TatorRestClient')
    @patch('application.qaqc.tator.dropcam.routes.init_tator_api', return_value=(None, None))
    def test_seafloor_images_check_renders_without_fetching_localizations(
            self,
            _mock_init_tator_api,
            mock_route_client,
            mock_processor_client,
            client,
    ):
        route_client = mock_route_client.return_value
        route_client.get_sections.return_value = [
            {'id': 10, 'name': 'deploy-10', 'path': 'Cruise.dscm.10'},
            {'id': 11, 'name': 'deploy-11', 'path': 'Cruise.dscm.11'},
        ]
        route_client.get_medias_for_sections.return_value = [_media(1, 10, '120, 480'), _media(2, 11, '')]
        processor_client = mock_processor_client.return_value
        processor_client.get_section_by_id.side_effect = lambda section_id: {
            'id': section_id,
            'name': f'deploy-{section_id}',
            'path': f'Cruise.dscm.{section_id}',
        }

        with client.session_transaction() as session:
            session['tator_token'] = 'token'
        response = client.get('/qaqc/tator/dropcam/check/seafloor-images?project=26&section=10&section=11')

        assert response.status_code == 200
        assert b'src="/tator/frame/1/120?preview=true"' in response.data
        assert b'src="/tator/frame/1/480?preview=true"' in response.data
        assert b'None recorded' in response.data  # deploy-11 has no seafloor image
        assert b'data-media-id="1"' in response.data  # what the delete button sends
        assert b'120, 480' in response.data  # raw value shown for troubleshooting
        route_client.get_medias_for_sections.assert_called_once_with(26, [10, 11])
        processor_client.get_medias_for_sections.assert_not_called()
        processor_client.get_localizations.assert_not_called()


@patch('application.qaqc.tator.dropcam.routes.TatorRestClient')
class TestDeleteSeafloorImage:
    def test_writes_back_the_remaining_frames(self, mock_client, client):
        tator_client = mock_client.return_value
        tator_client.get_media_by_id.return_value = _media(1, 10, '120, 480')
        _log_in(client)

        response = client.delete('/qaqc/tator/dropcam/media/1/seafloor-image/480')

        assert response.status_code == 200
        assert response.json == {'seafloor_image': '120'}
        tator_client.update_media_attributes.assert_called_once_with(1, {'Seafloor Image': '120'})

    def test_clears_the_value_when_removing_the_last_frame(self, mock_client, client):
        tator_client = mock_client.return_value
        tator_client.get_media_by_id.return_value = _media(1, 10, '480')
        _log_in(client)

        response = client.delete('/qaqc/tator/dropcam/media/1/seafloor-image/480')

        assert response.status_code == 200
        tator_client.update_media_attributes.assert_called_once_with(1, {'Seafloor Image': ''})

    def test_returns_conflict_without_updating_when_frame_was_already_removed(self, mock_client, client):
        tator_client = mock_client.return_value
        tator_client.get_media_by_id.return_value = _media(1, 10, '120')
        _log_in(client)

        response = client.delete('/qaqc/tator/dropcam/media/1/seafloor-image/480')

        assert response.status_code == 409
        assert response.json == {'error': 'Frame 480 is no longer a seafloor image for clip-1'}
        tator_client.update_media_attributes.assert_not_called()

    def test_returns_conflict_without_updating_when_value_is_not_a_list_of_frames(self, mock_client, client):
        tator_client = mock_client.return_value
        tator_client.get_media_by_id.return_value = _media(1, 10, '480 | camera bounce')
        _log_in(client)

        response = client.delete('/qaqc/tator/dropcam/media/1/seafloor-image/480')

        assert response.status_code == 409
        tator_client.update_media_attributes.assert_not_called()

    def test_passes_through_tator_error_status(self, mock_client, client):
        tator_client = mock_client.return_value
        tator_client.get_media_by_id.return_value = _media(1, 10, '480')
        tator_client.update_media_attributes.side_effect = requests.HTTPError(response=MagicMock(status_code=403))
        _log_in(client)

        response = client.delete('/qaqc/tator/dropcam/media/1/seafloor-image/480')

        assert response.status_code == 403
        assert response.json == {'error': 'Unable to update Tator'}

    def test_requires_tator_login(self, mock_client, client):
        response = client.delete('/qaqc/tator/dropcam/media/1/seafloor-image/480')

        assert response.status_code == 401
        mock_client.assert_not_called()


def _log_in(client):
    with client.session_transaction() as session:
        session['tator_token'] = 'token'
