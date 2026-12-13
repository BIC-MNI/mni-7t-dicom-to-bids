import json
from pathlib import Path

import pytest
from pydicom.dataset import FileDataset, FileMetaDataset

from mni_7t_dicom_to_bids.dataclass import DicomSeriesInfo
from mni_7t_dicom_to_bids.metadata.sidecar import get_reference_amplitude, patch_sidecar_metadata


def make_series(tmp_path: Path, header: str | None) -> DicomSeriesInfo:
    path = tmp_path / 'input.dcm'
    dataset = FileDataset(path, {}, file_meta=FileMetaDataset(), preamble=b'\0' * 128)
    if header is not None:
        dataset.add_new((0x0029, 0x1020), 'OB', header.encode('latin-1'))
    dataset.save_as(path, implicit_vr=True)
    return DicomSeriesInfo('test', 1, [path])


@pytest.mark.parametrize('value', ['210.0', '258.491760254', '2.1e2'])
def test_extract_reference_amplitude(tmp_path: Path, value: str):
    series = make_series(
        tmp_path,
        'sTXSPEC.asNucleusInfo[1].flReferenceAmplitude = 999\r\n'
        f'  sTXSPEC.asNucleusInfo[0].flReferenceAmplitude\t = \t{value}\r\n',
    )
    assert get_reference_amplitude(series) == pytest.approx(float(value))


@pytest.mark.parametrize('header', [None, '', 'sTXSPEC.asNucleusInfo[1].flReferenceAmplitude = 999\n'])
def test_missing_reference_amplitude(tmp_path: Path, header: str | None):
    series = make_series(tmp_path, header)
    sidecar = tmp_path / 'sub-01_acq-neuromelaninMTw_T1w.json'
    sidecar.write_text('{"Manufacturer": "Siemens"}')
    patch_sidecar_metadata(tmp_path, series)
    assert json.loads(sidecar.read_text()) == {'Manufacturer': 'Siemens'}


@pytest.mark.parametrize('value', ['invalid', 'nan', 'inf', '-inf', '1e999'])
def test_invalid_reference_amplitude(tmp_path: Path, value: str, capsys: pytest.CaptureFixture[str]):
    series = make_series(tmp_path, f'sTXSPEC.asNucleusInfo[0].flReferenceAmplitude = {value}\n')
    assert get_reference_amplitude(series) is None
    assert 'Expected finite numeric reference amplitude' in capsys.readouterr().err


@pytest.mark.parametrize('name', [
    'sub-01_acq-neuromelaninMTw_T1w.json',
    'sub-01_acq-neuromelaninMTw_part-mag_T1w.json',
])
def test_reference_amplitude_sidecars_and_overrides(tmp_path: Path, name: str):
    series = make_series(tmp_path, 'sTXSPEC.asNucleusInfo[0].flReferenceAmplitude = 210.0\n')
    sidecar = tmp_path / name
    sidecar.write_text('{"Manufacturer": "Siemens"}')
    patch_sidecar_metadata(tmp_path, series)
    metadata = json.loads(sidecar.read_text())
    assert metadata == {'Manufacturer': 'Siemens', 'ReferenceAmplitude': 210.0}

    metadata['ReferenceAmplitude'] = 250.0
    sidecar.write_text(json.dumps(metadata))
    patch_sidecar_metadata(tmp_path, series)
    assert json.loads(sidecar.read_text())['ReferenceAmplitude'] == pytest.approx(250.0)

    patch_sidecar_metadata(tmp_path, series, sidecar={'ReferenceAmplitude': 300.0})
    assert json.loads(sidecar.read_text())['ReferenceAmplitude'] == pytest.approx(300.0)


@pytest.mark.parametrize('name', [
    'sub-01_T1w.json',
    'sub-01_acq-mprage_T1w.json',
    'sub-01_acq-neuromelaninMTwExtra_T1w.json',
])
def test_reference_amplitude_is_not_added_to_other_acquisitions(tmp_path: Path, name: str):
    series = make_series(tmp_path, 'sTXSPEC.asNucleusInfo[0].flReferenceAmplitude = 210.0\n')
    sidecar = tmp_path / name
    sidecar.write_text('{"Manufacturer": "Siemens"}')

    patch_sidecar_metadata(tmp_path, series)

    assert json.loads(sidecar.read_text()) == {'Manufacturer': 'Siemens'}
