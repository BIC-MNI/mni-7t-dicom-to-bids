import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from mni_7t_dicom_to_bids.args import Args, SkipErrorsArg, SkipUnknownsArg
from mni_7t_dicom_to_bids.convert_dicom_series import convert_dicom_series
from mni_7t_dicom_to_bids.dataclass import (
    RAW_BIDS_DATASET,
    BidsAcquisitionInfo,
    BidsSessionInfo,
    ConversionPlan,
    DicomSeriesInfo,
    PlannedAcquisition,
    PlannedDicomSeries,
)
from mni_7t_dicom_to_bids.patch_files import patch_phase_part
from mni_7t_dicom_to_bids.pipeline import mni_7t_dicom_to_bids


@pytest.mark.parametrize('units', ['rad', 'Hz'])
@pytest.mark.parametrize('extension', ['nii', 'nii.gz'])
def test_configured_removal_renames_image_and_sidecar(tmp_path: Path, extension: str, units: str):
    image = tmp_path / f'sub-01_part-phase_desc-frequency_T2starw.{extension}'
    sidecar = tmp_path / 'sub-01_part-phase_desc-frequency_T2starw.json'
    image.write_bytes(b'image')
    metadata = {'Units': units, 'ImageType': ['P'], 'note': 'keep'}
    sidecar.write_text(json.dumps(metadata))
    target = tmp_path / f'sub-01_desc-frequency_T2starw.{extension}'

    assert patch_phase_part(tmp_path, remove_phase_part=True) == {image: target}
    assert target.read_bytes() == b'image'
    assert json.loads((tmp_path / 'sub-01_desc-frequency_T2starw.json').read_text()) == metadata
    assert not image.exists() and not sidecar.exists()
    assert patch_phase_part(tmp_path, remove_phase_part=True) == {}


@pytest.mark.parametrize(
    'part, units', [('phase', 'Hz'), ('phase', 'rad'), ('phase', 'arbitrary'), ('phase', None), ('mag', 'Hz')],
)
def test_units_do_not_trigger_phase_removal(tmp_path: Path, part: str, units: str | None):
    image = tmp_path / f'sub-01_part-{part}_T2starw.nii.gz'
    image.write_bytes(b'image')
    sidecar = tmp_path / f'sub-01_part-{part}_T2starw.json'
    sidecar.write_text(json.dumps({'Units': units} if units is not None else {}))
    assert patch_phase_part(tmp_path) == {}
    assert image.exists() and sidecar.exists()


def test_configured_removal_respects_overwrite(tmp_path: Path):
    image = tmp_path / 'sub-01_part-phase_T2starw.nii.gz'
    image.write_bytes(b'new')
    sidecar = tmp_path / 'sub-01_part-phase_T2starw.json'
    sidecar.write_text('{"Units": "Hz"}')
    target = tmp_path / 'sub-01_T2starw.nii.gz'
    target.write_bytes(b'old')
    with pytest.raises(Exception, match='Files already exist'):
        patch_phase_part(tmp_path, remove_phase_part=True)
    assert image.exists() and sidecar.exists()
    assert target.read_bytes() == b'old'
    patch_phase_part(tmp_path, overwrite=True, remove_phase_part=True)
    assert target.read_bytes() == b'new'


@pytest.mark.parametrize('units_from_override', [False, True])
def test_pipeline_removes_configured_phase_before_pairing_and_retains_scan_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, units_from_override: bool
):
    monkeypatch.setattr('mni_7t_dicom_to_bids.metadata.sidecar.get_siemens_csa_header', Mock(return_value=None))
    dictionary = tmp_path / 'dictionary.json'
    frequency_mapping: dict[str, object] = {
        'series': 'frequency', 'datatype': 'anat', 'filename': 'desc-frequency_T2starw',
        'remove-phase-part': True,
    }
    if units_from_override:
        frequency_mapping['sidecar'] = {'Units': 'Hz'}
    dictionary.write_text(json.dumps({
        'bids-version': '1.11.1', 'ignored-series': [], 'trim-series-suffixes': [],
        'mappings': [
            {'series': 'magnitude', 'datatype': 'anat', 'filename': 'desc-frequency_T2starw'},
            frequency_mapping,
            {'series': 'phase', 'datatype': 'anat', 'filename': 'desc-unwrapped_T2starw'},
        ],
    }))
    sources = [DicomSeriesInfo(name, i, []) for i, name in enumerate(['magnitude', 'frequency', 'phase'])]
    monkeypatch.setattr('mni_7t_dicom_to_bids.pipeline.check_dicom_to_niix', lambda: None)
    monkeypatch.setattr('mni_7t_dicom_to_bids.pipeline.group_dicom_series', Mock(return_value=sources))

    def fake_niix(dicom_path: Path, output_path: Path, filename: str, args: object, **kwargs: object):
        phase = '_run-2_' in filename or 'desc-unwrapped' in filename
        metadata = {
            'ManufacturersModelName': 'MAGNETOM Terra',
            'ImageType': ['P' if phase else 'M'],
            'AcquisitionTime': '10:00:00',
        }
        if 'desc-unwrapped' in filename:
            # The preceding series is published with corrected names before this one starts.
            assert (session / 'anat' / (final + '.nii.gz')).exists()
            assert not (session / 'anat' / (old + '.nii.gz')).exists()
            metadata['Units'] = 'arbitrary'
        elif '_run-2_' in filename and not units_from_override:
            metadata['Units'] = 'Hz'
        name = filename + ('_ph' if phase else '')
        (output_path / (name + '.nii.gz')).write_bytes(b'image')
        (output_path / (name + '.json')).write_text(json.dumps(metadata))

    monkeypatch.setattr('mni_7t_dicom_to_bids.convert_dicom_series.run_dicom_to_niix', fake_niix)
    root = tmp_path / 'bids'
    session = root / 'sub-01/ses-01'
    session.mkdir(parents=True)
    scans_path = session / 'sub-01_ses-01_scans.tsv'
    old = 'sub-01_ses-01_run-2_part-phase_desc-frequency_T2starw'
    final = 'sub-01_ses-01_run-2_desc-frequency_T2starw'
    scans_path.write_text(f'filename\tnote\nanat/{old}.nii.gz\tkeep\n')
    args = Args(tmp_path, root, '01', '01', dictionary, SkipUnknownsArg(), SkipErrorsArg(), True, False)
    for _ in range(2):
        mni_7t_dicom_to_bids(args)
        assert not (session / 'anat' / (old + '.nii.gz')).exists()
        assert (session / 'anat' / (final + '.nii.gz')).exists()
        frequency = json.loads((session / 'anat' / (final + '.json')).read_text())
        assert frequency['Units'] == 'Hz'
        phase = json.loads(next(session.rglob('*part-phase_desc-unwrapped*.json')).read_text())
        assert phase['Units'] == 'arbitrary'
        # A frequency map must not cause a magnitude image to receive part-mag or change runs.
        assert (session / 'anat/sub-01_ses-01_run-1_desc-frequency_T2starw.nii.gz').exists()
        assert not list(session.rglob('*part-mag*'))
        assert f'anat/{final}.nii.gz\tkeep\n' in scans_path.read_text()
        assert old not in scans_path.read_text()


@pytest.mark.parametrize('overwrite', [False, True])
@pytest.mark.parametrize('collision_extension', ['nii.gz', 'json', 'bvec'])
def test_series_checks_corrected_destination_before_publishing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, overwrite: bool, collision_extension: str
):
    monkeypatch.setattr('mni_7t_dicom_to_bids.metadata.sidecar.get_siemens_csa_header', Mock(return_value=None))
    directory = tmp_path / 'sub-01/ses-01/anat'
    directory.mkdir(parents=True)
    stem = 'sub-01_ses-01_run-1_desc-frequency_T2starw'
    image = directory / (stem + '.nii.gz')
    collision = directory / (stem + '.' + collision_extension)
    collision.write_bytes(b'previous')

    def fake_niix(dicom_path: Path, output_path: Path, filename: str, args: object, **kwargs: object):
        name = filename + '_ph'
        (output_path / (name + '.nii.gz')).write_bytes(b'image')
        (output_path / (name + '.json')).write_text(json.dumps({'Units': 'Hz'}))
        (output_path / (name + '.bvec')).write_bytes(b'gradients')

    monkeypatch.setattr('mni_7t_dicom_to_bids.convert_dicom_series.run_dicom_to_niix', fake_niix)
    plan = ConversionPlan(acquisitions=[PlannedAcquisition(
        bids=BidsAcquisitionInfo(dataset=RAW_BIDS_DATASET, scan_type='anat', file_name='desc-frequency_T2starw'),
        series=[PlannedDicomSeries(DicomSeriesInfo('frequency', 1, []), remove_phase_part=True)],
    )])
    args = Args(tmp_path, tmp_path, '01', '01', None, SkipUnknownsArg(), SkipErrorsArg(), overwrite, False)
    result = convert_dicom_series(BidsSessionInfo('01', '01'), plan, args)

    assert not list(directory.glob('*part-phase*'))
    if overwrite:
        final_stem = stem.replace('_run-1', '')
        image = directory / (final_stem + '.nii.gz')
        assert [scan.image_path for scan in result.scans] == [image]
        assert image.read_bytes() == b'image'
        assert json.loads((directory / (final_stem + '.json')).read_text())['Units'] == 'Hz'
        assert (directory / (final_stem + '.bvec')).read_bytes() == b'gradients'
        scans = directory.parent / 'sub-01_ses-01_scans.tsv'
        assert scans.read_text() == f'filename\nanat/{image.name}\n'
    else:
        assert result.scans == []
        assert list(directory.iterdir()) == [collision]
        assert collision.read_bytes() == b'previous'
