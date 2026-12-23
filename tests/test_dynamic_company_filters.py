from __future__ import annotations

import unittest

from support import qt_app

from app.qt_ui.pages.data_page import DataPage, FilterMenuButton


class _Repository:
    def __init__(self) -> None:
        self.companies = ['Toutes', 'Société A']

    def company_options(self) -> list[str]:
        return list(self.companies)


class _FilterCapture:
    def __init__(self) -> None:
        self.items: list[str] = []

    def set_items(self, items: list[str]) -> None:
        self.items = list(items)


class DynamicCompanyFilterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = qt_app()

    def test_shared_refresh_reads_new_companies_from_repository(self) -> None:
        repository = _Repository()
        company_filter = _FilterCapture()
        page = type('PageStub', (), {})()
        page.repository = repository
        page.filter_widgets = {'company': company_filter}

        repository.companies.append('Société B')
        DataPage.refresh_filter_options(page)

        self.assertEqual(company_filter.items, ['Toutes', 'Société A', 'Société B'])

    def test_filter_keeps_a_selection_that_still_exists(self) -> None:
        button = FilterMenuButton('Société', ['Toutes', 'Société A'])
        button._action_triggered(button._menu.actions()[1])

        button.set_items(['Toutes', 'Société A', 'Société B'])

        self.assertEqual(button.currentText(), 'Société A')


if __name__ == '__main__':
    unittest.main()
