from pathlib import Path

from mni_7t_dicom_to_bids.dataclass import BidsSessionInfo, ConvertedScan
from mni_7t_dicom_to_bids.dataset_files import update_bidsignore
from mni_7t_dicom_to_bids.metadata.scans import update_scans_tsv


def register_scans(
    dataset_path: Path,
    session: BidsSessionInfo,
    scans: list[ConvertedScan],
    renamed_images: dict[Path, Path],
):
    """Register new scans and consume this operation's renames in the affected dataset."""
    session_path = dataset_path / f'sub-{session.subject}' / f'ses-{session.session}'
    renames = {source: target for source, target in renamed_images.items() if source.is_relative_to(session_path)}
    if not scans and not renames:
        return

    update_scans_tsv(dataset_path, session, scans, renames)
    update_bidsignore(dataset_path, scans, renames)
