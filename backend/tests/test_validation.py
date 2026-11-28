import pytest

from app.validation import normalize_kenyan_phone


@pytest.mark.parametrize(
    "written",
    ["0712 345 678", "712345678", "254712345678", "+254 712 345 678", "0712-345-678"],
)
def test_the_ways_kenyans_write_a_mobile_number(written):
    assert normalize_kenyan_phone(written) == "+254712345678"


def test_01_numbers_are_mobile_numbers_too():
    assert normalize_kenyan_phone("0110 123 456") == "+254110123456"


@pytest.mark.parametrize("written", ["", "12345", "0812 345 678", "+255712345678", "07123456789"])
def test_numbers_that_arent_kenyan_mobiles(written):
    assert normalize_kenyan_phone(written) is None
