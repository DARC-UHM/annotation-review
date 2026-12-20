from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.slide import Slide
from pptx.text.text import _Paragraph
from pptx.util import Inches, Pt

from application.tator.tator_attribute import TatorAttracted
from application.tator.tator_rest_client import TatorRestClient
from application.tator.tator_type import TatorLocalizationType


class ImageGuidePresentation:
    """
    Builds a PowerPoint image guide from a list of processed Tator localization records.
    Six images per slide (3x2 grid), each with a black header bar, grouped by phylum.
    If there are any reviewers, the first slide is a list of their names.
    """

    IMAGE_ASPECT_RATIO = 16 / 9
    IMAGE_WIDTH = Inches(3.0)
    IMAGE_HEIGHT = Inches(3.0 / IMAGE_ASPECT_RATIO)
    IMAGE_HEADER_HEIGHT = Inches(0.45)
    ROW_TOPS = [Inches(1.5), Inches(4.25)]  # header top for each row
    BORDER_WIDTH = Pt(1.5)
    MAX_FETCH_WORKERS = 12

    def __init__(self, tator_client: TatorRestClient, reviewers: list[str]):
        self.tator_client = tator_client
        self.reviewers = reviewers

    def build(self, records: list[dict]):
        pres = Presentation()
        image_slide_layout = pres.slide_layouts[6]
        fetched_images = self._fetch_all_images(records)

        if self.reviewers:
            self._add_reviewer_names(pres.slides.add_slide(image_slide_layout), self.reviewers)

        i = 0
        while i < len(records):
            slide = pres.slides.add_slide(image_slide_layout)
            current_phylum = records[i].get('phylum') or 'UNKNOWN PHYLUM'
            self._add_phylum_header(slide, current_phylum)
            for j in range(6):
                if i >= len(records):
                    break
                localization = records[i]
                if (localization.get('phylum') or 'UNKNOWN PHYLUM') != current_phylum:
                    break
                image_data = fetched_images.get(localization['observation_uuid'])
                if image_data is None:
                    i += 1
                    continue
                header_top = self.ROW_TOPS[j // 3]
                image_top = header_top + self.IMAGE_HEADER_HEIGHT
                left = Inches(0.5 + (j % 3) * 3.0)
                self._add_image_header(slide, localization, left, header_top)
                self._add_image(slide, image_data, left, image_top)
                if (TatorLocalizationType.is_dropcam(localization.get('type')) and
                        (localization.get('attracted') is None or localization['attracted'] == TatorAttracted.NOT_ATTRACTED)):
                    self._add_not_attracted_overlay(slide, left, image_top)
                i += 1
        return pres

    def _fetch_all_images(self, records: list[dict]) -> dict[str, BytesIO]:
        """Fetches images for all records concurrently. A failed fetch has no entry in the result."""
        images = {}
        with ThreadPoolExecutor(max_workers=self.MAX_FETCH_WORKERS) as executor:
            future_to_uuid = {
                executor.submit(self._fetch_normalized_image, localization): localization['observation_uuid']
                for localization in records
            }
            for n, future in enumerate(as_completed(future_to_uuid), start=1):
                observation_uuid = future_to_uuid[future]
                print(f'Processing image {n}/{len(records)}')
                try:
                    images[observation_uuid] = future.result()
                except Exception as e:
                    print(f'Error fetching image for localization {observation_uuid}: {e}')
        return images

    def _add_image(self, slide: Slide, image_data: BytesIO, left, top):
        picture = slide.shapes.add_picture(image_data, left, top, width=self.IMAGE_WIDTH, height=self.IMAGE_HEIGHT)
        picture.line.color.rgb = RGBColor(0, 0, 0)
        picture.line.width = self.BORDER_WIDTH

    def _add_image_header(self, slide: Slide, localization: dict, left: Inches, top: Inches):
        # Black background rectangle
        rect = slide.shapes.add_shape(
            autoshape_type_id=MSO_AUTO_SHAPE_TYPE.RECTANGLE,
            left=left - self.BORDER_WIDTH,
            top=top,
            width=self.IMAGE_WIDTH + 2 * self.BORDER_WIDTH,
            height=self.IMAGE_HEADER_HEIGHT,
        )
        rect.fill.solid()
        rect.fill.fore_color.rgb = RGBColor(0, 0, 0)
        rect.line.fill.background()

        # Text box over the rectangle
        text_box = slide.shapes.add_textbox(left, top, self.IMAGE_WIDTH, self.IMAGE_HEADER_HEIGHT)
        text_frame = text_box.text_frame
        text_frame.word_wrap = True
        text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        paragraph = text_frame.paragraphs[0]

        paragraph.alignment = PP_ALIGN.CENTER
        tentative_id = localization.get('tentative_id')
        morphospecies = localization.get('morphospecies')
        has_genus = bool(localization.get('genus'))
        has_family = bool(localization.get('family'))
        has_species = bool(localization.get('species'))
        self._make_run(paragraph, localization['scientific_name'], italic=has_genus)
        if has_genus and not has_species:
            self._make_run(paragraph, ' sp.')
        if tentative_id:
            self._make_run(paragraph, ' (')
            if tentative_id.startswith('or '):
                self._make_run(paragraph, 'or ')
                self._write_tentative_segment(paragraph, tentative_id[3:], has_family, has_genus)
            elif ' or ' in tentative_id:
                first, second = tentative_id.split(' or ')
                self._write_tentative_segment(paragraph, first, has_family, has_genus)
                self._make_run(paragraph, ' or ')
                self._write_tentative_segment(paragraph, second, has_family, has_genus)
            else:
                self._write_tentative_segment(paragraph, tentative_id, has_family, has_genus)
            self._make_run(paragraph, '?)')
        elif morphospecies:
            self._make_run(paragraph, ' (')
            self._make_run(paragraph, morphospecies, italic=has_family)
            self._make_run(paragraph, ')')

    def _write_tentative_segment(self, paragraph: _Paragraph, text: str, has_family: bool, has_genus: bool):
        self._make_run(paragraph, text, italic=has_family)
        if has_family and not has_genus and ' ' not in text.strip():
            self._make_run(paragraph, ' sp.')

    def _add_not_attracted_overlay(self, slide: Slide, left: Inches, image_top: Inches):
        overlay_height = Inches(0.35)
        text_box = slide.shapes.add_textbox(left, image_top + self.IMAGE_HEIGHT - overlay_height, self.IMAGE_WIDTH, overlay_height)
        text_frame = text_box.text_frame
        paragraph = text_frame.paragraphs[0]
        paragraph.alignment = PP_ALIGN.CENTER
        run = paragraph.add_run()
        run.text = 'NOT ATTRACTED'
        font = run.font
        font.name = 'Arial'
        font.size = Pt(14)
        font.color.rgb = RGBColor(0xff, 0x0, 0x0)
        font.bold = True

    def _fetch_normalized_image(self, localization: dict) -> BytesIO:
        """Fetches full frame from Tator, crops to localization bounds, and expands to 16:9 aspect ratio."""
        frame_bytes = self.tator_client.get_frame(localization['media_id'], frame=localization['frame'])
        img = Image.open(BytesIO(frame_bytes))
        img_width, img_height = img.width, img.height

        box_localization = localization['all_localizations'][0]  # there should only ever be one localization (the box)
        x, y = box_localization['points']
        w, h = box_localization['dimensions']
        left = int(x * img_width)
        upper = int(y * img_height)
        right = int((x + w) * img_width)
        lower = int((y + h) * img_height)

        # expand to 16:9 aspect ratio
        aspect_ratio = (right - left) / (lower - upper)
        if aspect_ratio < self.IMAGE_ASPECT_RATIO:
            delta = ((lower - upper) * self.IMAGE_ASPECT_RATIO - (right - left)) / 2
            left -= delta
            right += delta
        elif aspect_ratio > self.IMAGE_ASPECT_RATIO:
            delta = ((right - left) / self.IMAGE_ASPECT_RATIO - (lower - upper)) / 2
            upper -= delta
            lower += delta

        left, upper, right, lower = int(left), int(upper), int(right), int(lower)
        if left < 0:
            right += abs(left)
            left = 0
        if upper < 0:
            lower += abs(upper)
            upper = 0
        if right > img_width:
            left -= right - img_width
            right = img_width
        if lower > img_height:
            upper -= lower - img_height
            lower = img_height

        img = img.crop((left, upper, right, lower))
        output = BytesIO()
        img.save(output, format='JPEG')
        output.seek(0)
        return output

    @staticmethod
    def _add_reviewer_names(slide: Slide, reviewers: list[str]):
        height = Inches(6.5)
        text_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(9), height)
        text_frame = text_box.text_frame
        text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        text_frame.text = '\n'.join(reviewers)
        for paragraph in text_frame.paragraphs:
            paragraph.alignment = PP_ALIGN.CENTER
            font = paragraph.runs[0].font
            font.name = 'Arial'
            font.size = Pt(14)
            font.color.rgb = RGBColor(0, 0, 0)

    @staticmethod
    def _add_phylum_header(slide: Slide, phylum: str):
        text_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(9), Inches(0.5))
        text_frame = text_box.text_frame
        paragraph = text_frame.paragraphs[0]
        paragraph.alignment = PP_ALIGN.CENTER
        run = paragraph.add_run()
        run.text = ' '.join(list(phylum.upper()))
        font = run.font
        font.name = 'Arial'
        font.size = Pt(32)
        font.color.rgb = RGBColor(0, 0, 0)

    @staticmethod
    def _make_run(paragraph: _Paragraph, text: str, italic: bool = False):
        run = paragraph.add_run()
        run.text = text
        run.font.name = 'Arial'
        run.font.size = Pt(12)
        run.font.color.rgb = RGBColor(0xff, 0xff, 0xff)
        run.font.italic = italic
        return run
