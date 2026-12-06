# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Which microphones and outputs are shown and which one opens. The devices are Reborn's
(6/12/2026): two real microphones, seen by four APIs with different names."""

from grillo import audio_devices as A

_APIS = [
    {"name": "MME", "default_input_device": 1, "default_output_device": 4},
    {"name": "Windows DirectSound", "default_input_device": 9, "default_output_device": 12},
    {"name": "Windows WASAPI", "default_input_device": 23, "default_output_device": 21},
    {"name": "Windows WDM-KS", "default_input_device": 30, "default_output_device": 33},
]
_ROWS = [  # api, inputs, outputs, rate, name
    (0, 2, 0, 44100, "Microsoft Sound Mapper - Input"),
    (0, 2, 0, 44100, "Microfono (Realtek(R) Audio)"),
    (0, 1, 0, 44100, "Cuffia auricolare con microfono"),
    (0, 0, 2, 44100, "Microsoft Sound Mapper - Output"),
    (0, 0, 8, 44100, "Altoparlanti (Realtek(R) Audio)"),
    (0, 0, 2, 44100, "LG ULTRAWIDE (NVIDIA High Defin"),
    (0, 0, 2, 44100, "Realtek Digital Output (Realtek"),
    (0, 0, 2, 44100, "27GL850 (NVIDIA High Definition"),
    (0, 0, 2, 44100, "Auricolare e microtelefono (2- "),
    (1, 2, 0, 44100, "Driver primario di acquisizione suoni"),
    (1, 2, 0, 44100, "Microfono (Realtek(R) Audio)"),
    (1, 1, 0, 44100, "Cuffia auricolare con microfono (2- Wireless Controller)"),
    (1, 0, 2, 44100, "Driver audio principale"),
    (1, 0, 8, 44100, "Altoparlanti (Realtek(R) Audio)"),
    (1, 0, 2, 44100, "LG ULTRAWIDE (NVIDIA High Definition Audio)"),
    (1, 0, 2, 44100, "Realtek Digital Output (Realtek(R) Audio)"),
    (1, 0, 2, 44100, "27GL850 (NVIDIA High Definition Audio)"),
    (1, 0, 2, 44100, "Auricolare e microtelefono (2- Wireless Controller)"),
    (2, 0, 2, 48000, "LG ULTRAWIDE (NVIDIA High Definition Audio)"),
    (2, 0, 2, 48000, "Realtek Digital Output (Realtek(R) Audio)"),
    (2, 0, 2, 48000, "27GL850 (NVIDIA High Definition Audio)"),
    (2, 0, 2, 48000, "Altoparlanti (Realtek(R) Audio)"),
    (2, 0, 2, 32000, "Auricolare e microtelefono (2- Wireless Controller)"),
    (2, 2, 0, 48000, "Microfono (Realtek(R) Audio)"),
    (2, 2, 0, 48000, "Cuffia auricolare con microfono (2- Wireless Controller)"),
    (3, 0, 2, 32000, "Auricolare e microtelefono (Wireless Controller)"),
    (3, 1, 0, 16000, "Cuffia auricolare con microfono (Wireless Controller)"),
    (3, 0, 2, 48000, "Output (NVIDIA High Definition Audio)"),
    (3, 0, 2, 44100, "Output ()"),
    (3, 0, 2, 44100, "Headphones (Realtek HD Audio 2nd output)"),
    (3, 2, 0, 44100, "Microfono (Realtek HD Audio Mic input)"),
    (3, 0, 2, 44100, "SPDIF Out (Realtek HDA SPDIF Out)"),
    (3, 2, 0, 48000, "Missaggio stereo (Realtek HD Audio Stereo input)"),
    (3, 0, 8, 44100, "Speakers (Realtek HDA Primary output)"),
]


def reborn():
    return ([{"hostapi": a, "max_input_channels": i, "max_output_channels": o, "default_samplerate": float(r),
              "name": n} for a, i, o, r, n in _ROWS], _APIS)


def names(devices):
    return [d.name for d in devices]


def test_basic_shows_one_row_per_real_microphone():
    assert names(A.listing(A.INPUT, "auto", reborn)) == [
        "Cuffia auricolare con microfono (2- Wireless Controller)", "Microfono (Realtek(R) Audio)"]


def test_basic_shows_only_the_real_outputs():
    found = A.listing(A.OUTPUT, "auto", reborn)
    assert all(d.api == "wasapi" for d in found)
    assert len(found) == 5
    assert "Altoparlanti (Realtek(R) Audio)" in names(found)


def test_advanced_shows_all_of_the_chosen_api():
    mme = names(A.listing(A.INPUT, "mme", reborn))
    assert mme == ["Cuffia auricolare con microfono", "Microfono (Realtek(R) Audio)", "Microsoft Sound Mapper - Input"]
    assert "Missaggio stereo (Realtek HD Audio Stereo input)" in names(A.listing(A.INPUT, "wdmks", reborn))


def test_without_wasapi_basic_uses_mme_without_aliases():
    devices, apis = reborn()
    kept = [d for d in devices if d["hostapi"] != 2]
    query = lambda: (kept, apis[:2] + [{"name": "x"}] + apis[3:])  # noqa: E731
    assert A.auto_api(A.INPUT, query) == "mme"
    assert names(A.listing(A.INPUT, "auto", query)) == ["Cuffia auricolare con microfono",
                                                         "Microfono (Realtek(R) Audio)"]


def test_a_name_in_several_apis_opens_in_the_chosen_api():
    assert A.resolve(A.INPUT, "Microfono (Realtek(R) Audio)", "auto", reborn) == 23
    assert A.resolve(A.INPUT, "Microfono (Realtek(R) Audio)", "mme", reborn) == 1
    assert A.resolve(A.INPUT, "Microfono (Realtek(R) Audio)", "directsound", reborn) == 10


def test_names_saved_earlier_still_work():
    assert A.resolve(A.INPUT, "Cuffia auricolare con microfono", "auto", reborn) == 24  # the one cut by MME
    assert A.resolve(A.INPUT, "Microfono (Realtek HD Audio Mic input)", "auto", reborn) == 30  # only in WDM-KS
    assert A.resolve(A.INPUT, "7", "auto", reborn) == 7  # the number typed by hand


def test_empty_or_gone_is_the_default():
    assert A.resolve(A.INPUT, "", "auto", reborn) is None
    assert A.resolve(A.INPUT, "Un microfono staccato", "auto", reborn) is None
    assert A.resolve(A.OUTPUT, "", "wasapi", reborn) == 21  # the default of the chosen API


def test_wdmks_opens_the_microphone_with_its_channels():
    assert A.input_channels(30, reborn) == 2  # stereo: with one channel it would send nothing
    assert A.input_channels(26, reborn) == 1
    assert A.input_channels(23, reborn) == 1  # WASAPI: one, as always
    assert A.input_channels(None, reborn) == 1
