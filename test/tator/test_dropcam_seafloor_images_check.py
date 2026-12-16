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
@patch('application.tator.tator_localization_processor.TatorRestClient')
@patch('application.qaqc.tator.dropcam.routes.TatorRestClient')
@patch('application.qaqc.tator.dropcam.routes.init_tator_api', return_value=(None, None))
class TestDropcamSeafloorImagesCheck:
    def test_seafloor_images_check_renders_without_fetching_localizations(
            self,
            _mock_init_tator_api,
            mock_route_client,
            mock_processor_client,
            client,
    ):
        response = _get_seafloor_images_check(
            client,
            mock_route_client,
            mock_processor_client,
            section_ids=[10, 11],
            media=[_media(1, 10, '120|480'), _media(2, 11, '')],
        )

        assert response.status_code == 200
        mock_route_client.return_value.get_medias_for_sections.assert_called_once_with(26, [10, 11])
        mock_processor_client.return_value.get_medias_for_sections.assert_not_called()
        mock_processor_client.return_value.get_localizations.assert_not_called()

    def test_several_deployments_get_one_row_each(
            self,
            _mock_init_tator_api,
            mock_route_client,
            mock_processor_client,
            client,
    ):
        response = _get_seafloor_images_check(
            client,
            mock_route_client,
            mock_processor_client,
            section_ids=[10, 11],
            media=[_media(1, 10, '120|480'), _media(2, 11, '')],
        )

        assert response.data.count(b'<tr class="seafloorRow"') == 2
        assert response.data.count(b'aria-label="Next seafloor image"') == 1  # arrows for deploy-10's two images
        assert response.data.count(b'data-missing') == 1  # deploy-11 has no seafloor image
        # every image waits in data-src so the page can load them in order
        assert b'data-src="/tator/frame/1/120?preview=true"' in response.data
        assert b'data-src="/tator/frame/1/480?preview=true"' in response.data
        assert b' src="/tator/frame/' not in response.data
        assert b'data-media-id="1"' in response.data  # what the delete button sends
        assert b'120|480' in response.data  # raw value shown for troubleshooting

    def test_single_deployment_lists_every_image_in_its_own_row(
            self,
            _mock_init_tator_api,
            mock_route_client,
            mock_processor_client,
            client,
    ):
        response = _get_seafloor_images_check(
            client,
            mock_route_client,
            mock_processor_client,
            section_ids=[10],
            media=[_media(1, 10, '120|480'), _media(2, 10, 'see notes')],
        )

        assert response.data.count(b'<tr class="seafloorRow"') == 3  # one row per image, plus the invalid value
        assert response.data.count(b'class="seafloorSlide"') == 2
        assert b'aria-label="Next seafloor image"' not in response.data
        assert b'see notes' in response.data


@patch('application.qaqc.tator.dropcam.routes.TatorRestClient')
class TestDeleteSeafloorImage:
    def test_writes_back_the_remaining_frames(self, mock_client, client):
        tator_client = mock_client.return_value
        tator_client.get_media_by_id.return_value = _media(1, 10, '120|480|900')
        _log_in(client)

        response = client.delete('/qaqc/tator/dropcam/media/1/seafloor-image/480')

        assert response.status_code == 200
        assert response.json == {'seafloor_image': '120|900'}
        tator_client.update_media_attributes.assert_called_once_with(1, {'Seafloor Image': '120|900'})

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


def _get_seafloor_images_check(client, mock_route_client, mock_processor_client, *, section_ids, media):
    route_client = mock_route_client.return_value
    route_client.get_sections.return_value = [
        {'id': section_id, 'name': f'deploy-{section_id}', 'path': f'Cruise.dscm.{section_id}'}
        for section_id in section_ids
    ]
    route_client.get_medias_for_sections.return_value = media
    mock_processor_client.return_value.get_section_by_id.side_effect = lambda section_id: {
        'id': section_id,
        'name': f'deploy-{section_id}',
        'path': f'Cruise.dscm.{section_id}',
    }
    with client.session_transaction() as session:
        session['tator_token'] = 'token'
    sections = '&'.join(f'section={section_id}' for section_id in section_ids)
    return client.get(f'/qaqc/tator/dropcam/check/seafloor-images?project=26&{sections}')
