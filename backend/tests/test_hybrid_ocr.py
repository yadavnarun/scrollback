from app.pipeline.visual import HybridOcr, is_devanagari_line


def test_devanagari_line_detection():
    assert is_devanagari_line("नमस्ते दुनिया") is True
    assert is_devanagari_line("Losses hurt २x more") is False  # only a stray Devanagari digit
    assert is_devanagari_line("LOSS AVERSION") is False


class Rapid:
    def __init__(self, lines): self.lines = lines
    def read_scored(self, image): return self.lines


class Easy:
    def __init__(self, lines): self.lines, self.calls = lines, 0
    def read(self, image):
        self.calls += 1
        return self.lines


def test_english_frame_skips_easyocr():
    easy = Easy(["३O SECOND$"])
    out = HybridOcr(Rapid([("30 SECONDS", 0.95), ("OF NORTHERN PERU", 0.9)]), easy).read("f.jpg")
    assert out == ["30 SECONDS", "OF NORTHERN PERU"] and easy.calls == 0


def test_unreadable_script_adds_devanagari_lines_only():
    easy = Easy(["क्या आप जानते हैं", "Losses hurt २x more"])
    out = HybridOcr(Rapid([("Losses hurt 2x more", 0.93), ("??", 0.2)]), easy).read("f.jpg")
    assert out == ["Losses hurt 2x more", "क्या आप जानते हैं"] and easy.calls == 1


def test_cjk_and_low_confidence_lines_dropped():
    out = HybridOcr(Rapid([("可可可可", 0.5), ("PEl ble Lbe", 0.7), ("COCACHIMBA", 0.97)]), None).read("f.jpg")
    assert out == ["COCACHIMBA"]


def test_prepare_turns_on_hindi_mode_for_the_reel():
    easy = Easy(["क्या आप जानते हैं"])
    h = HybridOcr(Rapid([]), easy)
    h.prepare(["a.jpg", "b.jpg", "c.jpg", "d.jpg", "e.jpg"])
    assert easy.calls == 1  # stops sampling once Devanagari is found
    assert h.read("x.jpg") == ["क्या आप जानते हैं"]


def test_prepare_english_reel_keeps_easyocr_off():
    easy = Easy(["LOSS AVERSION"])
    h = HybridOcr(Rapid([("LOSS AVERSION", 0.99)]), easy)
    h.prepare(["a.jpg", "b.jpg"])
    calls = easy.calls
    h.read("x.jpg")
    assert easy.calls == calls
