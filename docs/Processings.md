# Processing

## File renamings and deletions

The converter applies the following renames and deletions to the generated files after conversion by `dcm2niix`:

| Condition | Processing |
|-----------|------------|
| A file has an `eN` component in its name | Replace it with the `echo-N` entity  |
| A file has a `ph` component in its name | Replace it with the `part-phase` entity |
| A file has the `TB1TFL` suffix | Divide series into `acq-anat` (odd runs) and `acq-sfam` (even runs), updating runs accordingly |
| A file has no `part-mag` entity, a `part-phase` equivalent, and `ImageType: [..., M]` in its JSON sidecar | Add the `part-mag` entity |
| A `dwi` file has the `run-2` entity | Replace the `run` entity with `part-phase`, updating runs accordingly |
| An acquisition has a single `run` entity | Remove the `run` entity |
| A `.bval` or `.bvec` file has the `MP2RAGE` suffix | Delete the file |
| A filename contains a standalone `ROI1` component | Delete the file |

## File sidecar metadata

The converter adds attributes to the generated JSON sidecars after conversion by `dcm2niix` if they are not already present:

| BIDS entity or suffix | Attribute | Value |
|-----------------------|-----------|-------|
| `part-phase` | `Units` | `rad` |
| `task-X` | `TaskName` | The file name task |
| `acq-neuromelaninMTw` | `ReferenceAmplitude` | `sTXSPEC.asNucleusInfo[0].flReferenceAmplitude` in the Siemens CSA header |
| `acq-neuromelaninMTw` | `MTFlipAngle` | `sWipMemBlock.adFree[2]` in the Siemens CSA header |
| `MP2RAGE` | `RepetitionTimePreparation` | The sidecar's `RepetitionTime` |
| `MP2RAGE` | `RepetitionTimeExcitation` | A built-in dictionary lookup using the sidecar's `ProtocolName` and `EchoTime` |
| `MP2RAGE` | `SlicesPerSlab` | `sKSpace.lImagesPerSlab` in the Siemens CSA header |
| `MP2RAGE` | `NumberShots` | `[SlicesPerSlab × (PartialFourier − 0.5), SlicesPerSlab × 0.5]` using the sidecar's `PartialFourier` |

## Dataset metadata

When `--dataset-files` is active, the converter creates or updates the following files:

### `dataset_description.json`

The converter updates the `dataset_description.json` file with the target BIDS version and converter/dcm2niix provenance in `GeneratedBy`, preserving unrelated metadata.

### `.bidsignore`

The converter updates the `.bidsignore` file with the default template and configured entries from the dictionary when these entries are present in the converted data.

### `participants.tsv` and `participants.json`

The converter updates the `participants.tsv` file with new subjects, preserving existing metadata if present.

### `sessions.tsv` and `sessions.json`

The converter updates the subject-level `sessions.tsv` file with new sessions and a `scanner` column derived from registered scans.

Scanners are identified from each scan's JSON sidecar:

| `ManufacturersModelName` | `SoftwareVersions` | scanner |
|---|---|---|
| `MAGNETOM Terra` | Any | `Siemens Terra 7T` |
| `MAGNETOM Terra.X` | Any | `Siemens Terra.X 7T` |
| `Investigational_Device_7T` | `syngo MR E12` | `Siemens Terra 7T` |

### `scans.tsv`

The converter updates the session-level `scans.tsv` file with new scans and updating file paths after renames, preserving existing metadata if present.

### `participants_7t_to_bids.tsv`

The converter updates `participants_7t_to_bids.tsv` with scan counts and conversion information.
