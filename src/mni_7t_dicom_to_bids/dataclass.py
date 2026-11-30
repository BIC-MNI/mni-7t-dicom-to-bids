from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True, order=True)
class BidsDatasetInfo:
    """A raw or named derivative BIDS dataset output target."""

    name: str = ''
    dataset_description: dict[str, object] | None = field(default=None, compare=False, hash=False)

    @property
    def is_derivative(self) -> bool:
        return self.name != ''


RAW_BIDS_DATASET = BidsDatasetInfo()


@dataclass(frozen=True)
class Citation:
    """A reference kept structured internally and rendered as text for BIDS metadata."""

    text: str
    url: str

    def render(self) -> str:
        return f'{self.text} {self.url}'


@dataclass(frozen=True)
class SequenceCredit:
    """Sequence attribution and references."""

    acknowledgement: str
    references: tuple[Citation, ...] = ()


@dataclass(frozen=True, order=True)
class DicomSeriesInfo:
    """
    Information about a DICOM series and its DICOM files found within a DICOM directory.
    """

    description: str
    """
    The DICOM series description.
    """

    number: int
    """
    The DICOM series number.
    """

    file_paths: list[Path] = field(compare=False)
    """
    The paths of the DICOM files of the series.
    """


@dataclass(frozen=True, order=True)
class BidsSessionInfo:
    """
    Information about a BIDS session directory.
    """

    subject: str
    """
    The BIDS subject label.
    """

    session: str
    """
    The BIDS session label.
    """


@dataclass(frozen=True, order=True)
class ConvertedScan:
    """
    A successfully converted scan.
    """

    image_path: Path
    dataset: BidsDatasetInfo = RAW_BIDS_DATASET
    credit: SequenceCredit | None = field(default=None, compare=False)
    bidsignore: bool | str = field(default=False, compare=False)


@dataclass
class ConversionResult:
    """
    A list of successfully converted scans.
    """

    scans: list[ConvertedScan] = field(default_factory=list[ConvertedScan])
    renamed_images: dict[Path, Path] = field(default_factory=dict)


@dataclass(frozen=True, order=True)
class BidsAcquisitionInfo:
    """
    Information about a BIDS acquisition directory.
    """

    dataset: BidsDatasetInfo
    """
    The raw or derivative BIDS dataset containing the acquisition.
    """

    scan_type: str
    """
    Name of the BIDS scan type of the acquisition.
    """

    file_name: str
    """
    Base name of the BIDS files of the acquisition.
    """


@dataclass(frozen=True, order=True)
class PlannedDicomSeries:
    """
    A DICOM series and its per-series conversion settings.
    """

    source: DicomSeriesInfo
    """
    The source DICOM series.
    """

    merge_images: bool = False
    """
    Whether dcm2niix should merge the images of the series into a single output.
    """

    sidecar: dict[str, object] = field(default_factory=dict[str, object], compare=False)
    """
    Literal metadata overrides applied to every output JSON sidecar of this series.
    """

    credit: SequenceCredit | None = field(default=None, compare=False)
    bidsignore: bool | str = field(default=False, compare=False)


@dataclass
class PlannedAcquisition:
    """
    A BIDS acquisition and the DICOM series that will produce it.
    """

    bids: BidsAcquisitionInfo
    series: list[PlannedDicomSeries] = field(default_factory=list[PlannedDicomSeries])


@dataclass
class ConversionPlan:
    """
    The complete result of mapping discovered DICOM series to conversion work.
    """

    acquisitions: list[PlannedAcquisition] = field(default_factory=list[PlannedAcquisition])
    ignored_series: list[DicomSeriesInfo] = field(default_factory=list[DicomSeriesInfo])
    unknown_series: list[DicomSeriesInfo] = field(default_factory=list[DicomSeriesInfo])


@dataclass
class DicomSeriesConversionsCounter:
    """
    Counters about the DICOM series BIDS conversion process.
    """

    total: int
    """
    The total number of DICOM series to convert to BIDS.
    """

    successes: int = 0
    """
    The number of DICOM series that were successfully converted to BIDS.
    """

    errors: int = 0
    """
    The number of DICOM series that were not successfully converted to BIDS.
    """

    @property
    def count(self) -> int:
        """
        The number of the current DICOM series to convert to BIDS.
        """

        return self.successes + self.errors + 1
