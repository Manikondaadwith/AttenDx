import os
import unittest
from unittest.mock import patch
from amoeba_config import configure_from_env, DEFAULT_URL

class AmoebaConfigTests(unittest.TestCase):
    def test_canonical_configuration(self):
        with patch.dict(os.environ, {"AMOEBA_PROVIDER":"groq", "AMOEBA_MODEL":"fixture", "GROQ_API_KEY":"fixture-key"}, clear=True), patch("amoeba.configure") as configure:
            configure_from_env()
            configure.assert_called_once_with("groq", DEFAULT_URL, "fixture-key", "fixture")

    def test_override_host_rejected(self):
        with patch.dict(os.environ, {"AMOEBA_MODEL":"fixture", "GROQ_API_KEY":"fixture-key", "AMOEBA_API_URL":"https://example.invalid/chat"}, clear=True), patch("amoeba.configure") as configure:
            configure_from_env()
            configure.assert_called_once_with("", "", "", "")

    def test_missing_model_does_not_configure(self):
        with patch.dict(os.environ, {"GROQ_API_KEY":"fixture-key"}, clear=True), patch("amoeba.configure") as configure:
            configure_from_env()
            configure.assert_called_once_with("", "", "", "")
