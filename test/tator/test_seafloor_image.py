import pytest

from application.tator.seafloor_image import parse_seafloor_frames, remove_seafloor_frame


class TestParseSeafloorFrames:
    @pytest.mark.parametrize('raw_value, expected', [
        ('1234', [1234]),
        ('1234|5678', [1234, 5678]),  # the protocol's format
        ('667 | 1461', [667, 1461]),
        ('144|452 | 672', [144, 452, 672]),
        ('1234;5678', [1234, 5678]),
        ('1234; 5678', [1234, 5678]),
        ('1234, 5678', [1234, 5678]),
        ('1234 5678', [1234, 5678]),
        ('900, 300 600', [900, 300, 600]),
        (' 1234 ', [1234]),
    ])
    def test_returns_frames(self, raw_value, expected):
        assert parse_seafloor_frames(raw_value) == expected

    @pytest.mark.parametrize('raw_value', [None, '', '  ', '-', '--'])
    def test_returns_no_frames_for_blank_values(self, raw_value):
        assert parse_seafloor_frames(raw_value) == []

    @pytest.mark.parametrize('raw_value', [
        'see notes',
        '1,234',  # could be frame 1234 or frames 1 and 234
        '123 | camera bounce 2 seconds later',
        '120, 480,',
        '120|480|',
        '120||480',
    ])
    def test_raises_for_values_that_are_not_a_list_of_frames(self, raw_value):
        with pytest.raises(ValueError):
            parse_seafloor_frames(raw_value)


class TestRemoveSeafloorFrame:
    @pytest.mark.parametrize('raw_value, frame, expected', [
        ('120|480', 480, '120'),
        ('120|480|900', 480, '120|900'),
        ('120 | 480 | 900', 480, '120|900'),
        ('120, 480, 900', 480, '120|900'),  # written back in the protocol's format
        ('120', 120, ''),
        ('120|120', 120, '120'),  # a frame entered twice loses one copy, matching the one row deleted on the page
    ])
    def test_returns_value_without_the_frame(self, raw_value, frame, expected):
        assert remove_seafloor_frame(raw_value, frame) == expected

    @pytest.mark.parametrize('raw_value', ['120', '', None, 'blurry'])
    def test_raises_when_frame_is_not_in_value(self, raw_value):
        with pytest.raises(ValueError):
            remove_seafloor_frame(raw_value, 480)
