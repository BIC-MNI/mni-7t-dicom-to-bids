import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from mni_7t_dicom_to_bids.args import Args, SkipErrorsArg, SkipUnknownsArg
from mni_7t_dicom_to_bids.dataclass import DicomSeriesInfo
from mni_7t_dicom_to_bids.dictionary import DicomDictionaryError, load_dicom_dictionary
from mni_7t_dicom_to_bids.patch_files import patch_files, patch_phase_part
from mni_7t_dicom_to_bids.pipeline import mni_7t_dicom_to_bids


@pytest.mark.parametrize('value', [True, False, None, 'true', 1])
def test_remove_phase_part_requires_boolean(tmp_path: Path, value: object):
    path = tmp_path / 'dictionary.json'
    path.write_text(json.dumps({
        'bids-version': '1.11.2', 'ignored-series': [], 'trim-series-suffixes': [],
        'mappings': [{
            'series': 'example', 'datatype': 'anat', 'filename': 'T2starw', 'remove-phase-part': value,
        }],
    }))
    if isinstance(value, bool):
        assert load_dicom_dictionary(path).mappings[0].remove_phase_part is value
    else:
        with pytest.raises(DicomDictionaryError, match='remove-phase-part'):
            load_dicom_dictionary(path)


@pytest.mark.parametrize('part', ['mag', 'real', 'imag', None])
def test_remove_phase_part_preserves_other_parts(tmp_path: Path, part: str | None):
    stem = 'sub-01' + (f'_part-{part}' if part else '') + '_T2starw'
    image = tmp_path / (stem + '.nii.gz')
    image.write_bytes(b'image')
    sidecar = tmp_path / (stem + '.json')
    sidecar.write_text('{"Units": "rad"}')
    assert patch_phase_part(tmp_path, remove_phase_part=True) == {}
    assert image.exists() and sidecar.exists()


def test_default_romeo_conversion_removes_phase_after_metadata_and_registers_echoes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr('mni_7t_dicom_to_bids.metadata.sidecar.get_siemens_csa_header', Mock(return_value=None))
    sources = [
        DicomSeriesInfo(f'{prefix}_anat-T2star_acq-me_gre_0.7iso_ASPIRE', index, [])
        for index, prefix in enumerate(['Romeo_P', 'Romeo_B0', 'Romeo_Mask', 'Aspire_P'])
    ]
    monkeypatch.setattr('mni_7t_dicom_to_bids.pipeline.check_dicom_to_niix', lambda: None)
    monkeypatch.setattr('mni_7t_dicom_to_bids.pipeline.group_dicom_series', Mock(return_value=sources))

    def fake_niix(dicom_path: Path, output_path: Path, filename: str, args: object, **kwargs: object):
        mask = 'desc-mask' in filename
        multiecho = 'desc-phaseunwrap' in filename or 'rec-aspire' in filename
        for echo in range(1, 6) if multiecho else [1]:
            name = filename + (f'_e{echo}' if multiecho else '') + ('' if mask else '_ph')
            metadata = {
                'ManufacturersModelName': 'MAGNETOM Terra',
                'ImageType': ['M' if mask else 'P'],
                'EchoTime': 0.0045 * echo,
            }
            (output_path / (name + '.nii.gz')).write_bytes(b'image')
            (output_path / (name + '.json')).write_text(json.dumps(metadata))

    monkeypatch.setattr('mni_7t_dicom_to_bids.convert_dicom_series.run_dicom_to_niix', fake_niix)
    root = tmp_path / 'bids'
    args = Args(tmp_path, root, '01', '01', None, SkipUnknownsArg(), SkipErrorsArg(), True, False)
    for _ in range(2):
        mni_7t_dicom_to_bids(args)
        session = root / 'derivatives/romeo/sub-01/ses-01'
        images = sorted(session.rglob('*.nii.gz'))
        assert len(images) == 7
        assert not list(session.rglob('*part-phase*'))
        assert not list(session.rglob('*run-*'))
        scans = (session / 'sub-01_ses-01_scans.tsv').read_text().splitlines()
        assert set(scans) == {'filename', *(f'anat/{image.name}' for image in images)}
        for echo in range(1, 6):
            sidecar = session / 'anat' / (
                f'sub-01_ses-01_acq-megre07_rec-romeo_echo-{echo}_desc-phaseunwrap_T2starw.json'
            )
            metadata = json.loads(sidecar.read_text())
            assert metadata['Units'] == 'rad'
            assert metadata['ImageType'] == ['P']
            assert metadata['EchoTime'] == pytest.approx(0.0045 * echo)
            assert metadata['SkullStripped'] is False
        b0 = next(session.rglob('*desc-B0*.json'))
        assert json.loads(b0.read_text())['Units'] == 'Hz'
        raw = root / 'sub-01/ses-01/anat'
        assert len(list(raw.glob('*part-phase*.nii.gz'))) == 5
        assert all(json.loads(path.read_text())['Units'] == 'rad' for path in raw.glob('*.json'))


def test_phase_removal_preserves_inferred_units_without_sidecar_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr('mni_7t_dicom_to_bids.metadata.sidecar.get_siemens_csa_header', Mock(return_value=None))
    stem = 'sub-01_T2starw_ph'
    (tmp_path / (stem + '.nii.gz')).write_bytes(b'image')
    (tmp_path / (stem + '.json')).write_text('{"ImageType": ["P"]}')
    patch_files(tmp_path, DicomSeriesInfo('phase', 1, []), remove_phase_part=True)
    assert (tmp_path / 'sub-01_T2starw.nii.gz').read_bytes() == b'image'
    assert json.loads((tmp_path / 'sub-01_T2starw.json').read_text()) == {'ImageType': ['P'], 'Units': 'rad'}
