import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from mni_7t_dicom_to_bids.args import Args, SkipErrorsArg, SkipUnknownsArg
from mni_7t_dicom_to_bids.convert_dicom_series import convert_dicom_series, get_bids_acquisition_file_name
from mni_7t_dicom_to_bids.dataclass import (
    RAW_BIDS_DATASET,
    BidsAcquisitionInfo,
    BidsDatasetInfo,
    BidsSessionInfo,
    ConversionPlan,
    ConvertedScan,
    DicomSeriesInfo,
    PlannedAcquisition,
    PlannedDicomSeries,
)
from mni_7t_dicom_to_bids.patch_files import patch_file_path, patch_magnitude_counterparts, patch_singleton_runs
from mni_7t_dicom_to_bids.pipeline import mni_7t_dicom_to_bids


def write_image(root: Path, name: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'image')
    return path


@pytest.mark.parametrize('extension', ['nii', 'nii.gz'])
@pytest.mark.parametrize('suffix', ['task-rest_bold', 'acq-multib70_dir-AP_sbref', 'acq-anat_TB1TFL'])
def test_singleton_components_and_echoes_are_renamed_together(tmp_path: Path, extension: str, suffix: str):
    entities, contrast = suffix.rsplit('_', 1)
    paths = [
        write_image(tmp_path, f'sub-01_{entities}_run-3_echo-{echo}_part-{part}_{contrast}.{extension}')
        for echo in [1, 2, 3]
        for part in ['mag', 'phase']
    ]
    expected = {path: path.with_name(path.name.replace('_run-3', '')) for path in paths}

    assert patch_singleton_runs([ConvertedScan(path) for path in paths]) == expected
    assert all(target.read_bytes() == b'image' for target in expected.values())
    assert all(not source.exists() for source in expected)
    assert patch_singleton_runs([ConvertedScan(path) for path in expected.values()]) == {}


def test_repeated_runs_keep_labels_with_missing_components_and_echoes(tmp_path: Path):
    paths = [
        write_image(tmp_path, 'sub-01_task-rest_run-1_echo-1_part-mag_bold.nii.gz'),
        write_image(tmp_path, 'sub-01_task-rest_run-1_echo-1_part-phase_bold.nii.gz'),
        write_image(tmp_path, 'sub-01_task-rest_run-3_echo-2_part-mag_bold.nii.gz'),
    ]
    assert patch_singleton_runs([ConvertedScan(path) for path in paths]) == {}
    assert all(path.exists() for path in paths)


@pytest.mark.parametrize('other', [
    'sub-02_run-2_T1w.nii.gz',
    'sub-01_ses-02_run-2_T1w.nii.gz',
    'sub-01_task-rest_run-2_T1w.nii.gz',
    'sub-01_acq-other_run-2_T1w.nii.gz',
    'sub-01_dir-PA_run-2_T1w.nii.gz',
    'sub-01_rec-other_run-2_T1w.nii.gz',
    'sub-01_inv-2_run-2_T1w.nii.gz',
    'sub-01_mt-on_run-2_T1w.nii.gz',
    'sub-01_run-2_desc-other_T1w.nii.gz',
    'sub-01_run-2_T2w.nii.gz',
    'derivatives/sub-01_run-2_T1w.nii.gz',
])
def test_other_acquisition_groups_do_not_prevent_cleanup_or_get_renamed(tmp_path: Path, other: str):
    image = write_image(tmp_path, 'sub-01_run-1_T1w.nii.gz')
    unrelated = write_image(tmp_path, other)
    target = tmp_path / 'sub-01_T1w.nii.gz'

    assert patch_singleton_runs([ConvertedScan(image)]) == {image: target}
    assert target.exists() and unrelated.exists()


def test_existing_run_prevents_cleanup_during_partial_conversion(tmp_path: Path):
    image = write_image(tmp_path, 'sub-01_run-1_echo-1_part-mag_bold.nii.gz')
    existing = write_image(tmp_path, 'sub-01_run-3_echo-2_part-phase_bold.nii')

    assert patch_singleton_runs([ConvertedScan(image)]) == {}
    assert image.exists() and existing.exists()


def test_existing_components_of_singleton_are_also_renamed(tmp_path: Path):
    image = write_image(tmp_path, 'sub-01_run-1_echo-1_part-mag_bold.nii.gz')
    existing = write_image(tmp_path, 'sub-01_run-1_echo-2_part-phase_bold.nii')
    expected = {path: path.with_name(path.name.replace('_run-1', '')) for path in [image, existing]}

    assert patch_singleton_runs([ConvertedScan(image)]) == expected
    assert all(target.exists() for target in expected.values())


def test_associated_files_are_renamed_and_all_collisions_checked_before_changes(tmp_path: Path):
    paths = [write_image(tmp_path, f'sub-01_run-1_part-{part}_dwi.nii.gz') for part in ['mag', 'phase']]
    for part in ['mag', 'phase']:
        stem = f'sub-01_run-1_part-{part}_dwi'
        (tmp_path / f'{stem}.json').write_text(json.dumps({'note': part}))
        for extension in ['bval', 'bvec']:
            (tmp_path / f'{stem}.{extension}').write_text(extension)
    collision = tmp_path / 'sub-01_part-phase_dwi.bvec'
    collision.write_text('previous')

    with pytest.raises(Exception, match='Files already exist'):
        patch_singleton_runs([ConvertedScan(path) for path in paths])
    assert all(path.exists() for path in paths)
    assert not (tmp_path / 'sub-01_part-mag_dwi.nii.gz').exists()
    assert collision.read_text() == 'previous'

    patch_singleton_runs([ConvertedScan(path) for path in paths], overwrite=True)
    for part in ['mag', 'phase']:
        stem = f'sub-01_part-{part}_dwi'
        assert (tmp_path / f'{stem}.nii.gz').read_bytes() == b'image'
        assert json.loads((tmp_path / f'{stem}.json').read_text()) == {'note': part}
        for extension in ['bval', 'bvec']:
            assert (tmp_path / f'{stem}.{extension}').read_text() == extension


def test_existing_runless_image_requires_overwrite(tmp_path: Path):
    image = write_image(tmp_path, 'sub-01_run-1_T1w.nii.gz')
    target = write_image(tmp_path, 'sub-01_T1w.nii.gz')
    target.write_bytes(b'previous')

    with pytest.raises(Exception, match='Files already exist'):
        patch_singleton_runs([ConvertedScan(image)])
    assert image.exists() and target.read_bytes() == b'previous'
    assert patch_singleton_runs([ConvertedScan(image)], overwrite=True) == {image: target}
    assert target.read_bytes() == b'image'


def test_runless_and_empty_inputs_are_unchanged(tmp_path: Path):
    image = write_image(tmp_path, 'sub-01_T1w.nii.gz')
    assert patch_singleton_runs([]) == {}
    assert patch_singleton_runs([ConvertedScan(image)]) == {}
    assert image.exists()


def test_single_series_gets_provisional_run():
    assert get_bids_acquisition_file_name(BidsSessionInfo('01', '01'), 'T1w', 1) == (
        'sub-01_ses-01_run-1_T1w'
    )


@pytest.mark.parametrize('source, normalized', [
    ('task-cloudy_run-{run}_bold_e1', 'task-cloudy_run-{run}_echo-1_bold'),
    ('acq-me_run-{run}_T2starw_e1', 'acq-me_run-{run}_echo-1_T2starw'),
    ('acq-mtw07_run-{run}_mt-on_MTR', 'acq-mtw07_mt-on_run-{run}_MTR'),
    ('acq-megre07_rec-aspire_run-{run}_T2starmap', 'acq-megre07_rec-aspire_run-{run}_T2starmap'),
])
@pytest.mark.parametrize('run_count', [1, 2])
def test_sequence_cleanup_preserves_runs_until_shared_pass(
    tmp_path: Path, source: str, normalized: str, run_count: int
):
    scans = []
    for run in range(1, run_count + 1):
        original = write_image(tmp_path, 'sub-01_' + source.format(run=run) + '.nii.gz')
        patch_file_path(original)
        expected = tmp_path / ('sub-01_' + normalized.format(run=run) + '.nii.gz')
        assert expected.exists()
        scans.append(ConvertedScan(expected))

    renames = patch_singleton_runs(scans)
    if run_count == 1:
        original = scans[0].image_path
        assert renames == {original: original.with_name(original.name.replace('_run-1', ''))}
    else:
        assert renames == {}
        assert all(scan.image_path.exists() for scan in scans)


@pytest.mark.parametrize('run_count', [1, 2])
def test_dwi_component_identification_defers_run_cleanup(tmp_path: Path, run_count: int):
    scans = []
    for acquisition in range(run_count):
        for component, run in [('M', acquisition * 2 + 1), ('P', acquisition * 2 + 2)]:
            # The first phase series uses the legacy run-2 fallback; later phases use dcm2niix's ph token.
            phase_token = '_ph' if component == 'P' and run > 2 else ''
            stem = f'sub-01_acq-test_dir-AP_run-{run}_dwi'
            metadata = {'ImageType': [component], 'AcquisitionTime': f'10:0{acquisition}:00'}
            image = write_image(tmp_path, stem + phase_token + '.nii.gz')
            sidecar = tmp_path / (stem + phase_token + '.json')
            sidecar.write_text(json.dumps(metadata))
            patch_file_path(image)
            patch_file_path(sidecar)
            part = '_part-phase' if component == 'P' else ''
            image = tmp_path / f'sub-01_acq-test_dir-AP_run-{run}{part}_dwi.nii.gz'
            assert image.exists()
            scans.append(ConvertedScan(image))

    paired = patch_magnitude_counterparts(scans)
    scans = [ConvertedScan(paired.get(scan.image_path, scan.image_path)) for scan in scans]
    patch_singleton_runs(scans)
    for acquisition in range(run_count):
        run = f'_run-{acquisition * 2 + 1}' if run_count > 1 else ''
        for part in ['mag', 'phase']:
            stem = f'sub-01_acq-test_dir-AP{run}_part-{part}_dwi'
            assert (tmp_path / (stem + '.nii.gz')).exists()
            assert (tmp_path / (stem + '.json')).exists()


@pytest.mark.parametrize('pair_count', [1, 2])
def test_tb1tfl_pair_decoding_defers_singleton_cleanup(tmp_path: Path, pair_count: int):
    scans = []
    for run in range(1, pair_count * 2 + 1):
        original = write_image(tmp_path, f'sub-01_acq-anat_run-{run}_TB1TFL.nii.gz')
        patch_file_path(original)
        acquisition = 'anat' if run % 2 else 'sfam'
        image = tmp_path / f'sub-01_acq-{acquisition}_run-{(run + 1) // 2}_TB1TFL.nii.gz'
        assert image.exists()
        scans.append(ConvertedScan(image))

    patch_singleton_runs(scans)
    for pair in range(1, pair_count + 1):
        run = f'_run-{pair}' if pair_count > 1 else ''
        for acquisition in ['anat', 'sfam']:
            assert (tmp_path / f'sub-01_acq-{acquisition}{run}_TB1TFL.nii.gz').exists()


@pytest.mark.parametrize('contrast', ['bold', 'sbref'])
def test_pipeline_preserves_metadata_through_pairing_and_cleanup_of_existing_echo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contrast: str
):
    monkeypatch.setattr('mni_7t_dicom_to_bids.metadata.sidecar.get_siemens_csa_header', Mock(return_value=None))
    session = tmp_path / 'sub-01/ses-01'
    directory = session / 'func'
    prefix = 'sub-01_ses-01_task-rest'
    original_mag = f'{prefix}_run-1_echo-1_{contrast}.nii.gz'
    original_phase = f'{prefix}_run-2_echo-1_part-phase_{contrast}.nii.gz'
    existing_echo = f'{prefix}_run-1_echo-2_part-mag_{contrast}.nii.gz'
    write_image(directory, existing_echo)
    scans_path = session / 'sub-01_ses-01_scans.tsv'
    scans_path.write_text(
        'filename\tnote\n'
        f'func/{original_mag}\tmag note\n'
        f'func/{original_phase}\tphase note\n'
        f'func/{existing_echo}\texisting echo note\n'
    )

    def fake_niix(dicom_path: Path, output_path: Path, filename: str, args: object, **kwargs: object):
        component = 'P' if '_run-2_' in filename else 'M'
        name = filename + '_e1' + ('_ph' if component == 'P' else '')
        write_image(output_path, name + '.nii.gz')
        (output_path / (name + '.json')).write_text(json.dumps({
            'ImageType': [component], 'AcquisitionTime': '10:00:00',
            'ManufacturersModelName': 'MAGNETOM Terra',
        }))

    dictionary = tmp_path / 'dictionary.json'
    dictionary.write_text(json.dumps({
        'bids-version': '1.11.1', 'ignored-series': [], 'trim-series-suffixes': [],
        'mappings': [{'series': 'rest', 'datatype': 'func', 'filename': f'task-rest_{contrast}'}],
    }))
    monkeypatch.setattr('mni_7t_dicom_to_bids.pipeline.check_dicom_to_niix', lambda: None)
    monkeypatch.setattr('mni_7t_dicom_to_bids.pipeline.group_dicom_series', Mock(return_value=[
        DicomSeriesInfo('rest', 1, []), DicomSeriesInfo('rest', 2, []),
    ]))
    monkeypatch.setattr('mni_7t_dicom_to_bids.convert_dicom_series.run_dicom_to_niix', fake_niix)
    args = Args(tmp_path, tmp_path, '01', '01', dictionary, SkipUnknownsArg(), SkipErrorsArg(), True, False)
    mni_7t_dicom_to_bids(args)

    assert scans_path.read_text() == (
        'filename\tnote\n'
        f'func/{prefix}_echo-1_part-mag_{contrast}.nii.gz\tmag note\n'
        f'func/{prefix}_echo-1_part-phase_{contrast}.nii.gz\tphase note\n'
        f'func/{prefix}_echo-2_part-mag_{contrast}.nii.gz\texisting echo note\n'
    )
    assert not list(directory.glob('*run-*'))
    assert len(list(directory.glob('*.nii.gz'))) == 3


@pytest.mark.parametrize('run_count', [1, 2])
@pytest.mark.parametrize('dataset', [RAW_BIDS_DATASET, BidsDatasetInfo('derived')])
def test_group_cleanup_updates_files_and_references_before_next_acquisition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, run_count: int, dataset: BidsDatasetInfo,
):
    monkeypatch.setattr('mni_7t_dicom_to_bids.metadata.sidecar.get_siemens_csa_header', Mock(return_value=None))
    root = tmp_path / 'derivatives/derived' if dataset.is_derivative else tmp_path
    session = root / 'sub-01/ses-01'
    directory = session / 'anat'
    directory.mkdir(parents=True)
    scans_path = session / 'sub-01_ses-01_scans.tsv'
    scans_path.write_text('filename\tnote\nanat/sub-01_ses-01_run-1_echo-1_T1w.nii.gz\tkeep\n')
    ignore = root / '.bidsignore'
    wildcard = 'sub-01/ses-01/anat/*_run-1_*.nii.gz'
    ignore.write_text(wildcard + '\n')
    expected = [
        directory / f'sub-01_ses-01{run}_echo-1_part-{part}_T1w.{extension}'
        for run in ([''] if run_count == 1 else ['_run-1', '_run-3'])
        for part in ['mag', 'phase']
        for extension in ['nii.gz', 'json', 'bval', 'bvec']
    ]

    def fake_niix(dicom_path: Path, output_path: Path, filename: str, args: object, **kwargs: object):
        if filename.endswith('_T2w'):
            assert all(path.is_file() for path in expected)
            registered = scans_path.read_text()
            ignored = ignore.read_text().splitlines()
            assert wildcard in ignored
            for path in expected:
                assert path.relative_to(root).as_posix() in ignored
                if path.name.endswith('.nii.gz'):
                    assert f'anat/{path.name}\t' in registered
            assert registered.count('\tkeep\n') == 1
            assert ('_run-' not in registered) == (run_count == 1)
            raise KeyboardInterrupt

        run = int(filename.split('_run-')[1].split('_')[0])
        if run == 2:
            # Singleton removal must wait for pairing and the remaining series.
            assert (directory / 'sub-01_ses-01_run-1_echo-1_T1w.nii.gz').exists()
            assert not (directory / 'sub-01_ses-01_echo-1_T1w.nii.gz').exists()
        phase = run % 2 == 0
        name = filename + '_e1' + ('_ph' if phase else '')
        write_image(output_path, name + '.nii.gz')
        (output_path / (name + '.json')).write_text(json.dumps({
            'ImageType': ['P' if phase else 'M'], 'AcquisitionTime': f'10:0{(run - 1) // 2}:00',
        }))
        for extension in ['bval', 'bvec']:
            (output_path / (name + '.' + extension)).write_text(extension)

    plan = ConversionPlan(acquisitions=[
        PlannedAcquisition(BidsAcquisitionInfo(dataset, 'anat', 'T1w'), [
            PlannedDicomSeries(DicomSeriesInfo('component', run, []), bidsignore=True)
            for run in range(1, run_count * 2 + 1)
        ]),
        PlannedAcquisition(BidsAcquisitionInfo(dataset, 'anat', 'T2w'), [
            PlannedDicomSeries(DicomSeriesInfo('interrupted', 99, [])),
        ]),
    ])
    monkeypatch.setattr('mni_7t_dicom_to_bids.convert_dicom_series.run_dicom_to_niix', fake_niix)
    args = Args(tmp_path, tmp_path, '01', '01', None, SkipUnknownsArg(), SkipErrorsArg(), False, False)
    with pytest.raises(KeyboardInterrupt):
        convert_dicom_series(BidsSessionInfo('01', '01'), plan, args)
    assert all(path.is_file() for path in expected)


@pytest.mark.parametrize('first, second', [
    ('acq-me_part-mag_MEGRE', 'acq-me_part-phase_MEGRE'),
    ('acq-me_echo-1_T2starw', 'acq-me_echo-2_T2starw'),
    ('acq-anat_TB1TFL', 'acq-sfam_echo-2_TB1TFL'),
])
def test_cleanup_waits_for_related_mappings_and_preserves_plan_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: str, second: str,
):
    monkeypatch.setattr('mni_7t_dicom_to_bids.metadata.sidecar.get_siemens_csa_header', Mock(return_value=None))
    session = BidsSessionInfo('01', '01')
    filenames = [first, 'acq-between_T1w', second, 'acq-last_T2w']
    expected_calls = [get_bids_acquisition_file_name(session, filename, 1) for filename in filenames]
    calls = []

    def fake_niix(dicom_path: Path, output_path: Path, filename: str, args: object, **kwargs: object):
        calls.append(filename)
        existing = list(tmp_path.rglob('*.nii.gz'))
        if filename == expected_calls[2]:
            assert len(existing) == 2
            assert all('_run-1_' in path.name for path in existing)
        elif filename == expected_calls[3]:
            assert len(existing) == 3
            assert all('_run-' not in path.name for path in existing)
        write_image(output_path, filename + '.nii.gz')
        (output_path / (filename + '.json')).write_text(json.dumps({
            'ImageType': ['P' if 'part-phase' in filename else 'M'], 'AcquisitionTime': '10:00:00',
        }))

    plan = ConversionPlan(acquisitions=[
        PlannedAcquisition(BidsAcquisitionInfo(RAW_BIDS_DATASET, 'anat', filename), [
            PlannedDicomSeries(DicomSeriesInfo(filename, index, [])),
        ]) for index, filename in enumerate(filenames)
    ])
    monkeypatch.setattr('mni_7t_dicom_to_bids.convert_dicom_series.run_dicom_to_niix', fake_niix)
    args = Args(tmp_path, tmp_path, '01', '01', None, SkipUnknownsArg(), SkipErrorsArg(), False, False)
    result = convert_dicom_series(session, plan, args)
    assert calls == expected_calls
    assert len(result.scans) == 4
    assert all(scan.image_path.is_file() and '_run-' not in scan.image_path.name for scan in result.scans)


@pytest.mark.parametrize('interrupted', [False, True])
def test_failed_series_and_interrupted_groups_keep_consistent_run_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interrupted: bool,
):
    monkeypatch.setattr('mni_7t_dicom_to_bids.metadata.sidecar.get_siemens_csa_header', Mock(return_value=None))

    def fake_niix(dicom_path: Path, output_path: Path, filename: str, args: object, **kwargs: object):
        if '_run-2_' in filename:
            if interrupted:
                raise KeyboardInterrupt
            raise RuntimeError('Conversion failed')
        write_image(output_path, filename + '.nii.gz')
        (output_path / (filename + '.json')).write_text('{}')

    plan = ConversionPlan(acquisitions=[PlannedAcquisition(
        BidsAcquisitionInfo(RAW_BIDS_DATASET, 'anat', 'T1w'),
        [PlannedDicomSeries(DicomSeriesInfo('scan', run, [])) for run in [1, 2]],
    )])
    monkeypatch.setattr('mni_7t_dicom_to_bids.convert_dicom_series.run_dicom_to_niix', fake_niix)
    args = Args(tmp_path, tmp_path, '01', '01', None, SkipUnknownsArg(), SkipErrorsArg(), False, False)
    if interrupted:
        with pytest.raises(KeyboardInterrupt):
            convert_dicom_series(BidsSessionInfo('01', '01'), plan, args)
    else:
        result = convert_dicom_series(BidsSessionInfo('01', '01'), plan, args)
        assert len(result.scans) == 1
    run = '_run-1' if interrupted else ''
    image = tmp_path / f'sub-01/ses-01/anat/sub-01_ses-01{run}_T1w.nii.gz'
    assert image.is_file()
    scans = tmp_path / 'sub-01/ses-01/sub-01_ses-01_scans.tsv'
    assert scans.read_text().splitlines() == ['filename', f'anat/{image.name}']
