from dataclasses import replace

import pytest

from ritmelli.features.devices.on_devices_opened_names_test import (
    BOTH,
    HEADPHONES,
    LISTED,
    MIC,
    SAME_LIST,
    Names,
    answer,
    answered,
)


@pytest.mark.parametrize(
    ("chosen", "lane", "gives", "again"),
    [
        (("Usb", ""), HEADPHONES, ("Mic", None), ("Usb", None)),
        (("default", "Set"), HEADPHONES, ("Usb", "Set"), ("default", "Set")),
        (("Cam", "default"), MIC, ("Cam", "Buds"), ("Cam", "default")),
        (("Usb", "Phones"), MIC, ("Usb", "Phones"), None),
    ],
)
def test_the_answer_to_the_second_of_two_choices_opens_what_the_first_chose(
    chosen: tuple[str, str], lane: str, gives: Names, again: Names | None
) -> None:
    mic, headphones = chosen
    first = replace(SAME_LIST, chosen_mic=mic, chosen_headphones=headphones)
    assert answered(first, lane, gives, gives) == answer(mic, headphones, again)


def test_a_device_chosen_before_a_list_has_it_stays_until_a_list_comes() -> None:
    cam = ("Cam", "Set")
    assert answered(SAME_LIST, BOTH, cam, cam) == answer(*cam)


def test_with_no_microphone_listed_the_answer_opens_nothing() -> None:
    no_mic, said = replace(LISTED, inputs=()), ("Mic", "Buds")
    assert answered(no_mic, BOTH, said, ("Mic", "Buds Pro")) == answer(*said)
