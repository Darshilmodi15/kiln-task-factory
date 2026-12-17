import click
import os
import pytest
import tempfile


def test_get_file_hash_default_algorithm():
    """Test that get_file_hash works with default sha256 algorithm."""
    with tempfile.NamedTemporaryFile(mode='wb', delete=False) as f:
        f.write(b"Hello, World!")
        temp_filename = f.name
    
    try:
        # Expected SHA256 hash for "Hello, World!"
        expected = "dffd6021bb2bd5b0af676290809ec3a53191dd81c7f70a4b28688a362182986f"
        result = click.utils.get_file_hash(temp_filename)
        assert result == expected
    finally:
        os.unlink(temp_filename)


def test_get_file_hash_md5_algorithm():
    """Test that get_file_hash works with md5 algorithm."""
    with tempfile.NamedTemporaryFile(mode='wb', delete=False) as f:
        f.write(b"Hello, World!")
        temp_filename = f.name
    
    try:
        # Expected MD5 hash for "Hello, World!"
        expected = "65a8e27d8879283831b664bd8b7f0ad4"
        result = click.utils.get_file_hash(temp_filename, 'md5')
        assert result == expected
    finally:
        os.unlink(temp_filename)


def test_get_file_hash_sha1_algorithm():
    """Test that get_file_hash works with sha1 algorithm."""
    with tempfile.NamedTemporaryFile(mode='wb', delete=False) as f:
        f.write(b"Testing SHA1 hash")
        temp_filename = f.name
    
    try:
        # Expected SHA1 hash for "Testing SHA1 hash"
        expected = "cb8ef05540ec0e47788887e42633668f1145399a"
        result = click.utils.get_file_hash(temp_filename, 'sha1')
        assert result == expected
    finally:
        os.unlink(temp_filename)


def test_get_file_hash_binary_file():
    """Test that get_file_hash works with binary files."""
    with tempfile.NamedTemporaryFile(mode='wb', delete=False) as f:
        f.write(b"\x00\x01\x02\x03\x04\x05\xff\xfe\xfd\xfc")
        temp_filename = f.name
    
    try:
        # Expected SHA256 hash for the binary content
        expected = "f1d2d2f924e986ac86fdf7b36c94bcdf32beec1552e6ad9f3a3e4c90be0d5a4f"
        result = click.utils.get_file_hash(temp_filename)
        assert result == expected
    finally:
        os.unlink(temp_filename)


def test_get_file_hash_large_file():
    """Test that get_file_hash works with larger files that require multiple chunks."""
    with tempfile.NamedTemporaryFile(mode='wb', delete=False) as f:
        # Write data larger than the chunk size to test chunking
        f.write(b"A" * 10000)
        temp_filename = f.name
    
    try:
        # Expected SHA256 hash for 10000 'A' characters
        expected = "3538d9de1dcc063d229115c9006d4e81e100048279286570422a63ba9520794d"
        result = click.utils.get_file_hash(temp_filename)
        assert result == expected
    finally:
        os.unlink(temp_filename)


def test_get_file_hash_nonexistent_file():
    """Test that get_file_hash raises FileNotFoundError for nonexistent files."""
    with pytest.raises(FileNotFoundError, match=r"File not found: nonexistent_file\.txt"):
        click.utils.get_file_hash("nonexistent_file.txt")


def test_get_file_hash_unsupported_algorithm():
    """Test that get_file_hash raises ValueError for unsupported algorithms."""
    with tempfile.NamedTemporaryFile(mode='wb', delete=False) as f:
        f.write(b"test data")
        temp_filename = f.name
    
    try:
        with pytest.raises(ValueError, match=r"Unsupported hash algorithm: invalid_algorithm"):
            click.utils.get_file_hash(temp_filename, 'invalid_algorithm')
    finally:
        os.unlink(temp_filename)


def test_get_file_hash_empty_file():
    """Test that get_file_hash works with empty files."""
    with tempfile.NamedTemporaryFile(mode='wb', delete=False) as f:
        # Empty file
        temp_filename = f.name
    
    try:
        # Expected SHA256 hash for empty file
        expected = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        result = click.utils.get_file_hash(temp_filename)
        assert result == expected
    finally:
        os.unlink(temp_filename)
