import os
import tempfile
import unittest
from pathlib import Path

from grimmory_sync.categories import Categories, Category, CategoryError, load_categories
from grimmory_sync.config import ConfigError, load_settings


class SettingsTest(unittest.TestCase):
    def write(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
        handle.write(text)
        handle.close()
        os.chmod(handle.name, 0o600)
        self.addCleanup(os.unlink, handle.name)
        return Path(handle.name)

    def test_file_then_env(self):
        path = self.write('url = "http://host:6060/"\nuser = "tagger"\npassword = "secret"\n')
        settings = load_settings(path, env={"GRIMMORY_USER": "other"})
        self.assertEqual((settings.url, settings.user, settings.password),
                         ("http://host:6060", "other", "secret"))
        self.assertEqual(settings.missing(), [])

    def test_missing_file(self):
        settings = load_settings(Path("/nonexistent/config.toml"), env={})
        self.assertEqual(settings.missing(), ["url", "user", "password"])

    def test_unknown_key(self):
        with self.assertRaises(ConfigError):
            load_settings(self.write('pasword = "x"\n'), env={})


class CategoriesTest(unittest.TestCase):
    def test_shipped_file(self):
        categories = load_categories()
        self.assertIn("Post-Apocalyptic", categories.names)
        self.assertTrue(all(" " not in n for n in categories.names))

    def test_duplicates(self):
        with self.assertRaises(CategoryError):
            Categories([Category("Art", "palette", "x"), Category("Art", "palette", "y")])


if __name__ == "__main__":
    unittest.main()
