import pytest
from app import clean_sql, validate_sql

def test_clean_sql():
    raw_sql = "```sql\nSELECT * FROM users;\n```"
    cleaned = clean_sql(raw_sql)
    assert cleaned.upper().startswith("SELECT")
    assert "```" not in cleaned

def test_validate_sql_allows_select():
    valid_query = "SELECT * FROM test_table WHERE id = 1"
    is_valid, _ = validate_sql(valid_query)
    assert is_valid is True

def test_validate_sql_blocks_delete():
    invalid_query = "DELETE FROM test_table WHERE id = 1"
    is_valid, reason = validate_sql(invalid_query)
    assert is_valid is False
    assert "Güvenlik politikası gereği sadece SELECT" in reason

def test_validate_sql_blocks_drop():
    invalid_query = "DROP TABLE test_table"
    is_valid, reason = validate_sql(invalid_query)
    assert is_valid is False
    assert "Güvenlik politikası" in reason
