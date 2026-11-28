import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from altai_feed.text import Exceptions, KeywordFilter, clean_title, title_case
from altai_feed.urls import clean_url

EXC = Exceptions.load(Path(__file__).resolve().parents[1] / "titlecase_exceptions.txt")


class TitleCaseEN(unittest.TestCase):
    def tc(self, s):
        return title_case(s, "en", EXC)

    def test_basic(self):
        self.assertEqual(self.tc("saudi arabia deports nearly 14,000 expatriates in security campaigns"),
                         "Saudi Arabia Deports Nearly 14,000 Expatriates in Security Campaigns")

    def test_minor_words_and_first_last(self):
        self.assertEqual(self.tc("the war of the world is on"), "The War of the World Is On")
        self.assertEqual(self.tc("what is it for"), "What Is It For")

    def test_long_prepositions_capitalized(self):
        self.assertEqual(self.tc("talks with iran from doha into the night"), "Talks With Iran From Doha Into the Night")

    def test_never_lowercase_caps(self):
        self.assertEqual(self.tc("IRGC and UAE sign OPEC+ deal"), "IRGC and UAE Sign OPEC+ Deal")
        self.assertEqual(self.tc("Trump says US OR Iran"), "Trump Says US OR Iran")

    def test_capitalized_minor_lowered(self):
        self.assertEqual(self.tc("Iran And Israel Trade Fire In Gaza"), "Iran and Israel Trade Fire in Gaza")
        self.assertEqual(self.tc("Iran Signs A Deal"), "Iran Signs a Deal")

    def test_names_and_prefixes(self):
        self.assertEqual(self.tc("al-Zaidi meets McDonald in baghdad"), "al-Zaidi Meets McDonald in Baghdad")
        self.assertEqual(self.tc("new iPhone banned in iran"), "New iPhone Banned in Iran")

    def test_hyphen_apostrophe_digits(self):
        self.assertEqual(self.tc("US-led strike hits iran's 5-year-old site"), "US-led Strike Hits Iran's 5-year-old Site")

    def test_colon(self):
        self.assertEqual(self.tc("analysis: the war in yemen"), "Analysis: The War in Yemen")

    def test_quotes(self):
        self.assertEqual(self.tc("erdogan: ‘a new era’ for the region"), "Erdogan: ‘A New Era’ for the Region")

    def test_last_word_minor(self):
        self.assertEqual(self.tc("who is iran looking to?"), "Who Is Iran Looking To?")


class TitleCaseTR(unittest.TestCase):
    def tc(self, s):
        return title_case(s, "tr", EXC)

    def test_basic(self):
        self.assertEqual(self.tc("ankara ile tahran arasında yeni dönem"), "Ankara ile Tahran Arasında Yeni Dönem")

    def test_dotted_i(self):
        self.assertEqual(self.tc("ırak ve iran sınırında gerilim"), "Irak ve İran Sınırında Gerilim")

    def test_minor_and_ya_da(self):
        self.assertEqual(self.tc("savaş mı barış mı, ya da ikisi de"), "Savaş mı Barış mı, ya da İkisi de")
        self.assertEqual(self.tc("İran Ve Irak İle Görüşme"), "İran ve Irak ile Görüşme")

    def test_first_word_forced_last_not(self):
        self.assertEqual(self.tc("ve sonunda anlaşma mı"), "Ve Sonunda Anlaşma mı")

    def test_apostrophe(self):
        self.assertEqual(self.tc("türkiye'nin yeni hamlesi"), "Türkiye'nin Yeni Hamlesi")


class CleanTitle(unittest.TestCase):
    def test_entities_pipe_space(self):
        self.assertEqual(clean_title("Iran &amp; Iraq  |  talks\n"), "Iran & Iraq / talks")


class Keywords(unittest.TestCase):
    kw = KeywordFilter(["Iran", "Israeli", "West Bank", "Türkiye", "Erdoğan", "Bab el-Mandeb", "Saudi", "UAE"])

    def test_whole_word(self):
        self.assertIsNotNone(self.kw.match("Iran fires missiles"))
        self.assertIsNone(self.kw.match("Iranisation of nothing"))
        self.assertIsNone(self.kw.match("Tirana hosts summit"))

    def test_suffixes(self):
        self.assertIsNotNone(self.kw.match("Iran's nuclear plan"))
        self.assertIsNotNone(self.kw.match("Iran’s nuclear plan"))
        self.assertIsNotNone(self.kw.match("Israelis protest"))
        self.assertIsNotNone(self.kw.match("Saudis gather"))
        self.assertIsNotNone(self.kw.match("Iran-backed militia"))

    def test_case_and_turkish(self):
        self.assertIsNotNone(self.kw.match("TÜRKİYE'S economy"))
        self.assertIsNotNone(self.kw.match("türkiye büyüyor"))
        self.assertIsNotNone(self.kw.match("ERDOĞAN speaks"))
        self.assertIsNotNone(self.kw.match("ships near bab el-mandeb"))
        self.assertIsNotNone(self.kw.match("settlers in the west bank"))
        self.assertIsNotNone(self.kw.match("uae"))


class Urls(unittest.TestCase):
    P = ["utm_*", "fbclid", "at_*"]

    def test_strip(self):
        self.assertEqual(clean_url("HTTPS://Gulfnews.com/a/b?utm_source=x&id=5&fbclid=1#frag", self.P),
                         "https://gulfnews.com/a/b?id=5")
        self.assertEqual(clean_url("https://x.com/a?at_medium=rss", self.P), "https://x.com/a")


if __name__ == "__main__":
    unittest.main()
