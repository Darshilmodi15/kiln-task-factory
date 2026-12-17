import click
import os
import tempfile
import pytest


def test_load_cli_resource_with_explicit_package_root():
    """Test loading a resource with explicit package root."""
    with tempfile.TemporaryDirectory() as temp_dir:
        resource_file = os.path.join(temp_dir, "test.txt")
        with open(resource_file, "w") as f:
            f.write("Hello, World!")
        
        content = click.utils.load_cli_resource("test.txt", temp_dir)
        assert content == "Hello, World!"


def test_load_cli_resource_auto_package_root():
    """Test loading a resource with automatic package root detection."""
    with tempfile.TemporaryDirectory() as temp_dir:
        resource_file = os.path.join(temp_dir, "auto_test.txt")
        with open(resource_file, "w") as f:
            f.write("Auto detection works!")
        
        # Since we can't easily mock the frame inspection, we'll test that
        # the function works when called from within the temp directory context
        # by creating a simple test script and executing it
        test_script = os.path.join(temp_dir, "test_script.py")
        with open(test_script, "w") as f:
            f.write(f"""
import sys
sys.path.insert(0, {repr(os.path.dirname(click.__file__))})
import utils
content = utils.load_cli_resource("auto_test.txt")
print(repr(content))
""")
        
        import subprocess
        result = subprocess.run([sys.executable, test_script], 
                              cwd=temp_dir, capture_output=True, text=True)
        assert result.returncode == 0
        assert "'Auto detection works!'" in result.stdout


def test_load_cli_resource_path_traversal_blocked():
    """Test that path traversal attempts are blocked."""
    with pytest.raises(ValueError, match="Invalid resource path: ../ is not allowed"):
        click.utils.load_cli_resource("../secret.txt")
    
    # Test with backslash on Windows-like paths too
    with pytest.raises(ValueError, match="Invalid resource path: ../ is not allowed"):
        click.utils.load_cli_resource("..\\secret.txt")


def test_load_cli_resource_file_not_found():
    """Test that FileNotFoundError is raised for missing files."""
    with tempfile.TemporaryDirectory() as temp_dir:
        with pytest.raises(FileNotFoundError, match=f"Resource file not found at {temp_dir}/nonexistent.txt"):
            click.utils.load_cli_resource("nonexistent.txt", temp_dir)


def test_load_cli_resource_cannot_determine_root():
    """Test that ValueError is raised when package root cannot be determined."""
    # This simulates being called in a context where frame inspection fails
    # We'll test this by calling from an unusual context
    with pytest.raises(ValueError, match="Could not determine package root automatically"):
        # Call from a context that doesn't have a proper file path
        exec("import click.utils; click.utils.load_cli_resource('test.txt')")


def test_load_cli_resource_with_subdirectory():
    """Test loading a resource from a subdirectory."""
    with tempfile.TemporaryDirectory() as temp_dir:
        subdir = os.path.join(temp_dir, "templates")
        os.makedirs(subdir)
        resource_file = os.path.join(subdir, "config.ini")
        with open(resource_file, "w") as f:
            f.write("[settings]\ndebug = true")
        
        content = click.utils.load_cli_resource("templates/config.ini", temp_dir)
        assert content == "[settings]\ndebug = true"


def test_load_cli_resource_empty_file():
    """Test loading an empty resource file."""
    with tempfile.TemporaryDirectory() as temp_dir:
        resource_file = os.path.join(temp_dir, "empty.txt")
        with open(resource_file, "w") as f:
            f.write("")
        
        content = click.utils.load_cli_resource("empty.txt", temp_dir)
        assert content == ""


def test_load_cli_resource_unicode_content():
    """Test loading a resource file with unicode content."""
    with tempfile.TemporaryDirectory() as temp_dir:
        resource_file = os.path.join(temp_dir, "unicode.txt")
        with open(resource_file, "w", encoding="utf-8") as f:
            f.write("Unicode content: 🚀 🌟 ✨")
        
        content = click.utils.load_cli_resource("unicode.txt", temp_dir)
        assert content == "Unicode content: 🚀 🌟 ✨"
