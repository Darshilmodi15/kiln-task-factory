import click
import pytest
import warnings
from click.testing import CliRunner


def test_metadata_basic():
    """Test basic metadata attachment to commands."""
    
    @click.command()
    @click.metadata(category="admin", version="1.2.0", owner="dev-team")
    def user_add():
        return "User added"
    
    # Check that metadata is attached
    assert hasattr(user_add, '__metadata__')
    assert user_add.__metadata__ == {
        'category': 'admin',
        'version': '1.2.0',
        'owner': 'dev-team'
    }


def test_metadata_multiple_decorators():
    """Test that multiple metadata decorators merge correctly."""
    
    @click.command()
    @click.metadata(category="admin", version="1.0.0")
    @click.metadata(version="1.2.0", deprecated=False)
    def user_modify():
        return "User modified"
    
    # Later metadata should override earlier metadata
    assert hasattr(user_modify, '__metadata__')
    assert user_modify.__metadata__ == {
        'category': 'admin',
        'version': '1.2.0',
        'deprecated': False
    }


def test_metadata_reserved_key_error():
    """Test that using reserved metadata key raises ValueError."""
    
    with pytest.raises(ValueError, match="'__metadata__' is a reserved metadata key"):
        @click.command()
        @click.metadata(__metadata__="invalid", category="admin")
        def invalid_cmd():
            pass


def test_metadata_with_group_inheritance():
    """Test that child commands inherit parent group metadata."""
    
    @click.group()
    @click.metadata(category="database", owner="db-team")
    def db():
        pass

    @db.command()
    @click.metadata(version="2.1.0", deprecated=True)
    def backup():
        return "Backup completed"
    
    # Check group metadata
    assert hasattr(db, '__metadata__')
    assert db.__metadata__ == {
        'category': 'database',
        'owner': 'db-team'
    }
    
    # Check command metadata with inheritance
    assert hasattr(backup, '__metadata__')
    assert backup.__metadata__ == {
        'category': 'database',  # inherited
        'owner': 'db-team',      # inherited
        'version': '2.1.0',
        'deprecated': True
    }


def test_metadata_deprecated_warning():
    """Test that deprecated commands show warning when invoked."""
    
    @click.command()
    @click.metadata(category="legacy", deprecated=True)
    def old_command():
        return "Old command executed"
    
    runner = CliRunner()
    
    # Capture warnings
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        result = runner.invoke(old_command)
        
        # Check that command executed successfully
        assert result.exit_code == 0
        assert result.output == "Old command executed\n"
        
        # Check that deprecation warning was issued
        assert len(w) == 1
        assert issubclass(w[0].category, DeprecationWarning)
        assert "The command 'old-command' is deprecated and will be removed in a future version." in str(w[0].message)


def test_metadata_non_deprecated_no_warning():
    """Test that non-deprecated commands don't show warnings."""
    
    @click.command()
    @click.metadata(category="current", deprecated=False)
    def current_command():
        return "Current command executed"
    
    runner = CliRunner()
    
    # Capture warnings
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        result = runner.invoke(current_command)
        
        # Check that command executed successfully
        assert result.exit_code == 0
        assert result.output == "Current command executed\n"
        
        # Check that no warnings were issued
        assert len(w) == 0


def test_metadata_with_group_and_subcommands():
    """Test complex scenario with group inheritance and multiple subcommands."""
    
    @click.group()
    @click.metadata(category="system", team="ops")
    def system():
        pass

    @system.command()
    @click.metadata(action="start", version="1.0")
    def start():
        return "System started"

    @system.command()
    @click.metadata(action="stop", deprecated=True)
    def stop():
        return "System stopped"

    @system.command()
    @click.metadata(action="status")
    def status():
        return "System status"
    
    # Check group metadata
    assert system.__metadata__ == {'category': 'system', 'team': 'ops'}
    
    # Check subcommand metadata with inheritance
    assert start.__metadata__ == {'category': 'system', 'team': 'ops', 'action': 'start', 'version': '1.0'}
    assert stop.__metadata__ == {'category': 'system', 'team': 'ops', 'action': 'stop', 'deprecated': True}
    assert status.__metadata__ == {'category': 'system', 'team': 'ops', 'action': 'status'}
    
    # Test that only deprecated command shows warning
    runner = CliRunner()
    
    # Non-deprecated command should not warn
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        result = runner.invoke(start)
        assert result.exit_code == 0
        assert len(w) == 0
    
    # Deprecated command should warn
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        result = runner.invoke(stop)
        assert result.exit_code == 0
        assert len(w) == 1
        assert issubclass(w[0].category, DeprecationWarning)
