"""
Helpers for the "Seafloor Image" media attribute, a free text field that holds the frame number(s) of a clip's seafloor
image(s), e.g. "1234" or "1234|5678" (a clip can have several when the camera rotates on station). The annotation
protocol separates frames with a vertical bar and no spaces, but some values use commas, semicolons or spaces instead.
"""
import re

SEAFLOOR_IMAGE_ATTRIBUTE = 'Seafloor Image'

# values people use to mean "no seafloor image"
_BLANK_VALUES = ['', '-', '--']
# what the protocol uses between frames when writing a value back to Tator
_FRAME_DELIMITER = '|'


def parse_seafloor_frames(raw_value: str | None) -> list[int]:
    """
    Returns the frame numbers in a "Seafloor Image" value. Frames can be separated by a vertical bar or semicolon (with
    or without spaces), a comma and a space, or spaces, e.g. "1234|5678", "1234 | 5678", "1234; 5678", "1234, 5678", or
    "1234 5678". Blank values have no frames. Raises a ValueError for anything else, like "see notes" or "1,234" (which
    could be one frame or two).
    """
    if raw_value is None or raw_value.strip() in _BLANK_VALUES:
        return []
    frames = re.split(r'\s*[|;]\s*|\s*,\s+|\s+', raw_value.strip())
    if not all(frame.isdecimal() for frame in frames):
        raise ValueError(f'"{raw_value}" is not a list of frame numbers')
    return [int(frame) for frame in frames]


def remove_seafloor_frame(raw_value: str | None, frame: int) -> str:
    """
    Returns the "Seafloor Image" value with the given frame taken out, e.g. removing 480 from "120|480|900" gives
    "120|900", and removing the last frame gives "". The remaining frames are written back in the protocol's format
    (separated by a vertical bar, no spaces) whatever they were separated by before. Raises a ValueError if the value
    doesn't have that frame (e.g. someone already removed it).
    """
    frames = parse_seafloor_frames(raw_value)
    if frame not in frames:
        raise ValueError(f'Frame {frame} is not in "{raw_value}"')
    frames.remove(frame)  # only the first match, so a frame entered twice still has one row left on the page
    return _FRAME_DELIMITER.join(str(remaining_frame) for remaining_frame in frames)
