"""Tests for parsing uploaded CSV and JSON files (upload.py)."""

import json

import pytest

from app.upload import MAX_ERRORS_REPORTED, UploadError, parse_csv, parse_json

M = "m1"
HEADER = "decided_at,prediction_score,decision_outcome,true_label,attr_sex,amount,purpose\n"
GOOD = "2025-01-01T00:00:00Z,0.8,1,1,F,120.5,A40\n"


def csv_bytes(*rows, header=HEADER):
    return (header + "".join(rows)).encode()


def test_valid_csv_is_converted_into_records():
    result = parse_csv(csv_bytes(GOOD, "2025-01-01T01:00:00Z,0.2,0,,M,300,A41\n"), M)
    assert result.rejected == 0 and len(result.records) == 2
    first, second = result.records
    assert first.model_id == M
    assert first.prediction_score == 0.8 and first.decision_outcome == 1
    assert first.true_label == 1
    assert first.features == {"amount": 120.5, "purpose": "A40"}
    assert first.protected_attrs == {"sex": "F"}
    assert second.true_label is None


def test_numbers_become_numbers_and_empty_cells_become_null():
    result = parse_csv(csv_bytes("2025-01-01T00:00:00Z,0.5,1,,F,,A40\n"), M)
    assert result.records[0].features == {"amount": None, "purpose": "A40"}
    result = parse_csv(csv_bytes("2025-01-01T00:00:00Z,0.5,1,,F,7,1_000\n"), M)
    assert result.records[0].features == {"amount": 7, "purpose": "1_000"}


def test_integer_valued_float_text_is_accepted_for_outcome():
    result = parse_csv(csv_bytes("2025-01-01T00:00:00Z,0.5,1.0,0.0,F,1,x\n"), M)
    assert len(result.records) == 1
    assert result.records[0].decision_outcome == 1 and result.records[0].true_label == 0


def test_no_attr_columns_means_no_protected_attrs():
    header = "decided_at,prediction_score,decision_outcome,amount\n"
    result = parse_csv(csv_bytes("2025-01-01T00:00:00Z,0.5,1,9\n", header=header), M)
    assert result.records[0].protected_attrs is None


def test_bad_rows_are_rejected_with_their_row_number_and_good_rows_are_kept():
    bad_score = "2025-01-01T01:00:00Z,1.7,1,1,F,1,x\n"
    naive_time = "2025-01-01T02:00:00,0.4,1,1,F,1,x\n"
    result = parse_csv(csv_bytes(GOOD, bad_score, GOOD, naive_time), M)
    assert len(result.records) == 2 and result.rejected == 2
    assert [e["row"] for e in result.errors] == [3, 5]
    assert "prediction_score" in result.errors[0]["error"]
    assert "decided_at" in result.errors[1]["error"]


def test_nan_in_a_feature_is_rejected():
    result = parse_csv(csv_bytes("2025-01-01T00:00:00Z,0.5,1,,F,nan,x\n"), M)
    assert result.records == [] and result.rejected == 1
    assert "finite" in result.errors[0]["error"]


def test_rows_with_the_wrong_number_of_cells_are_rejected():
    result = parse_csv(csv_bytes(GOOD, "2025-01-01T00:00:00Z,0.5\n", GOOD.strip() + ",extra\n"), M)
    assert len(result.records) == 1 and result.rejected == 2
    assert "fewer" in result.errors[0]["error"] and "more" in result.errors[1]["error"]


def test_model_id_column_must_match_the_upload_model():
    header = "model_id," + HEADER
    ok = f"{M},{GOOD}"
    other = f"other,{GOOD}"
    result = parse_csv(csv_bytes(ok, other, header=header), M)
    assert len(result.records) == 1 and result.rejected == 1
    assert "does not match" in result.errors[0]["error"]


def test_missing_required_column_rejects_the_whole_file():
    with pytest.raises(UploadError, match="prediction_score"):
        parse_csv(b"decided_at,decision_outcome\n2025-01-01T00:00:00Z,1\n", M)


def test_empty_file_and_header_only_file_are_rejected():
    with pytest.raises(UploadError):
        parse_csv(b"", M)
    with pytest.raises(UploadError):
        parse_csv(HEADER.encode(), M)


def test_utf8_bom_and_windows_line_endings_are_handled():
    content = ("\ufeff" + HEADER + GOOD).replace("\n", "\r\n").encode("utf-8")
    result = parse_csv(content, M)
    assert len(result.records) == 1 and result.rejected == 0


def test_error_list_is_capped_but_rejected_count_is_complete():
    bad = "2025-01-01T00:00:00Z,9,1,1,F,1,x\n"
    result = parse_csv(csv_bytes(*([bad] * (MAX_ERRORS_REPORTED + 25))), M)
    assert result.rejected == MAX_ERRORS_REPORTED + 25
    assert len(result.errors) == MAX_ERRORS_REPORTED


def record(**changes):
    base = {
        "decided_at": "2025-01-01T00:00:00Z",
        "features": {"amount": 1},
        "prediction_score": 0.5,
        "decision_outcome": 1,
    }
    base.update(changes)
    return base


def test_json_list_without_model_id_uses_the_upload_model():
    content = json.dumps([record(), record(prediction_score=0.1)]).encode()
    result = parse_json(content, M)
    assert len(result.records) == 2 and result.rejected == 0
    assert result.records[0].model_id == M


def test_json_object_with_records_key_is_accepted():
    result = parse_json(json.dumps({"records": [record()]}).encode(), M)
    assert len(result.records) == 1


def test_json_bad_records_are_rejected_with_their_position():
    content = json.dumps([record(), record(prediction_score=2), "text", record(model_id="other")]).encode()
    result = parse_json(content, M)
    assert len(result.records) == 1 and result.rejected == 3
    assert [e["row"] for e in result.errors] == [2, 3, 4]


def test_json_nan_literal_is_rejected_per_record():
    content = b'[{"decided_at":"2025-01-01T00:00:00Z","features":{"a":NaN},"prediction_score":0.5,"decision_outcome":1}]'
    result = parse_json(content, M)
    assert result.records == [] and result.rejected == 1


def test_json_file_level_problems_raise_upload_error():
    for content in (b"not json", b'{"a": 1}', b"[]", b"\xff\xfe\x00"):
        with pytest.raises(UploadError):
            parse_json(content, M)
