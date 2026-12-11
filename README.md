# MNI 7T DICOM to BIDS converter

[![version](https://img.shields.io/github/v/tag/BIC-MNI/mni-7t-dicom-to-bids)](https://github.com/BIC-MNI/mni-7t-dicom-to-bids)
[![GHCR Version](https://img.shields.io/github/v/release/BIC-MNI/mni-7t-dicom-to-bids?label=GHCR%20version&color=blue)](https://github.com/BIC-MNI/mni-7t-dicom-to-bids/pkgs/container/mni-7t-dicom-to-bids)
[![GHCR](https://img.shields.io/badge/container-GHCR-blue?logo=docker)](https://github.com/BIC-MNI/mni-7t-dicom-to-bids/pkgs/container/mni-7t-dicom-to-bids)
[![License: GPL v3](https://img.shields.io/github/license/BIC-MNI/mni-7t-dicom-to-bids?color=blue)](https://www.gnu.org/licenses/gpl-3.0)
[![GitHub issues](https://img.shields.io/github/issues/BIC-MNI/mni-7t-dicom-to-bids)](https://github.com/BIC-MNI/mni-7t-dicom-to-bids/issues)
[![GitHub pull requests](https://img.shields.io/github/issues-pr/BIC-MNI/mni-7t-dicom-to-bids)](https://github.com/BIC-MNI/mni-7t-dicom-to-bids/pulls)
[![GitHub stars](https://img.shields.io/github/stars/BIC-MNI/mni-7t-dicom-to-bids.svg?style=flat&label=⭐%EF%B8%8F%20stars&color=brightgreen)](https://github.com/BIC-MNI/mni-7t-dicom-to-bids/stargazers)

This project is the MNI 7T DICOM to BIDS converter, which is used at the Montreal Neurological Institute-Hospital to convert 7 Tesla DICOM scans to BIDS.

## Contributing

If you want to contribute to the MNI 7T DICOM to BIDS converter, read the contribution guide [here](./CONTRIBUTING.md).

## Usage

### Executable

You can download the latest version of the converter as an executable [here](https://github.com/bic-mni/mni-7t-dicom-to-bids/releases/tag/latest). This executable should work on all Debian-based machines (including Ubuntu) from Debian 11 or newer.

To run the executable, use the following command:

```sh
mni7t_dcm2bids <dicom_study_path> <bids_dataset_path> --subject <subject_label> --session <session_label>
```

The input DICOM directory must contain the DICOM files of a single session. The output BIDS directory can either be an empty directory (which can be created by the script) or be an existing BIDS directory (in which case the converted session is added to the existing BIDS).

### Docker

You can run the latest version of the converter as a Docker image using the following command:

```sh
docker run ghcr.io/bic-mni/mni-7t-dicom-to-bids <dicom_study_path> <bids_dataset_path> --subject <subject_label> --session <session_label>
```

You can find more information about the converter Docker image [here](https://github.com/bic-mni/mni-7t-dicom-to-bids/pkgs/container/mni-7t-dicom-to-bids). You might need to add bind mounts (`--mount` option) to link the input and output directories of the converter to the host.

### Apptainer

You can also use the aforementioned Docker image of the converter with Apptainer using the following command:

```sh
apptainer run docker://ghcr.io/bic-mni/mni-7t-dicom-to-bids <dicom_study_path> <bids_dataset_path> --subject <subject_label> --session <session_label>
```

Similarly, you might need to use bind paths (`--bind` option) to link the input and output directories of the converter to the host.

### Python

Finally, you can also install the converter as a Python package. To do so, run the following command in the relevant Python environment:

```sh
pip install git+https://github.com/bic-mni/mni-7t-dicom-to-bids
```

This command also installs the recommended version of [dcm2niix](https://github.com/rordenlab/dcm2niix).

To also the recommended version of the BIDS validator, use the `validator` extra:

```sh
pip install "mni_7t_dicom_to_bids[validator] @ git+https://github.com/bic-mni/mni-7t-dicom-to-bids"
```

## Target software version

| **Software**       | **Version**     |
|--------------------|-----------------|
| BIDS Specification | `v1.11.2`       |
| BIDS Validator     | `v2.4.1`        |
| dcm2niix           | `v1.0.20260416` |

## Configuration

This converter can be configured to work with any DICOM series or BIDS naming convention by providing it with a custom dictionary JSON or JSON5 file.

```sh
mni7t_dcm2bids --dictionary dictionary.json ...
```

See the [configuration documentation](./docs/Configuration.md) for more information about the configuration file format.

## Default dictionary

This converter can be used with any DICOM to BIDS dictionary, but comes with a default dictionary aimed at the MNI BIC MRI acquisitions. See the the [default DICOM to BIDS dictionary documentation](./docs/Dictionary.md) for more information.

## Processing and metadata

This converter performs various built-in filename corrections, file cleanup, acquisition metadata updates, and dataset metadata insertion, on top of `dcm2niix`. See the [processing documentation](./docs/Processings.md) for more information.

## Compilation

This converter can be compiled and distributed as an executable using PyInstaller. See the
[`compilation documentation`](./docs/Compilation.md) for more information.

## Related repositories

This DICOM to BIDS converter is a rewrite of Raul Cruces' [MPN 7T pipeline DICOM to BIDS converter](https://github.com/rcruces/MPN_7T_pipeline). The present converter aims to provide a similar behavior (up to versions) with enhanced safety checks, portability, performance, and maintainability.
