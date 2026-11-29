# SPDX-FileCopyrightText: 2026 EPAM Systems, Inc.
# SPDX-License-Identifier: Apache-2.0
"""Check supported contribution owners without relaxing the license gate."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('quality_gate', ROOT / 'tools/quality_gate.py')
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)


class CopyrightTests(unittest.TestCase):
    def check(self, owner, license_name='Apache-2.0'):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source.py'
            copyright_tag = 'SPDX-FileCopyright' + 'Text'
            license_tag = 'SPDX-License-' + 'Identifier'
            source.write_text(f'# {copyright_tag}: 2026 {owner}\n'
                              f'# {license_tag}: {license_name}\n')
            with patch.object(GATE, 'ROOT', root):
                return GATE.check_spdx([source])

    def test_existing_and_epam_contributions_are_recognized(self):
        for owner in ('maninblack', 'EPAM Systems, Inc.'):
            with self.subTest(owner=owner):
                self.assertEqual(self.check(owner), [])

    def test_unknown_owner_and_wrong_license_remain_rejected(self):
        self.assertTrue(any('copyright' in error for error in self.check('Unknown')))
        self.assertTrue(any('license' in error for error in
                            self.check('EPAM Systems, Inc.', 'MIT')))
