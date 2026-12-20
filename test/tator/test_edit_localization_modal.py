import re


def _options(html: str, select_id: str) -> list[str]:
    select = re.search(rf'<select id="{select_id}"[^>]*>(.*?)</select>', html, re.DOTALL).group(1)
    return re.findall(r'<option>(.*?)</option>', select)


class TestEditTatorLocalizationModal:
    """The dropdowns must offer every choice Tator has, or editing a record with a missing choice would clear it."""

    def _render(self, app) -> str:
        with app.app_context():
            return app.jinja_env.get_template('components/modals/edit-tator-localization.html').render()

    def test_attracted_choices(self, app):
        assert _options(self._render(app), 'editAttracted') == ['--', 'Attracted', 'Not Attracted']

    def test_qualifier_choices(self, app):
        assert _options(self._render(app), 'editQualifier') == ['--', 'stet.', 'indet.', 'cf.', 'aff.']

    def test_reason_choices(self, app):
        assert _options(self._render(app), 'editReason') == ['--', 'To be re-examined', 'Non-target taxon']

    def test_categorical_abundance_choices(self, app):
        assert _options(self._render(app), 'editCatAbundance') == ['--', '1-19', '20-49', '50-99', '100-999', '1000+']
