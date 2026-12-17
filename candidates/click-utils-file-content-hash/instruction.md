Add a utility function `get_file_hash` to `src/click/utils.py` that computes the content hash of a file using a specified hashing algorithm.

The function signature should be:
```python
def get_file_hash(filename: str, algorithm: str = 'sha256') -> str
```

Requirements:
1. The function must accept a filename (str) and an optional algorithm parameter (str) with default 'sha256'
2. It should return the hexadecimal digest of the file's content hash as a string
3. Supported algorithms are those available in the hashlib module (e.g., 'md5', 'sha1', 'sha256', 'sha512')
4. For non-existent files, raise a `FileNotFoundError` with message "File not found: {filename}"
5. For unsupported algorithms, raise a `ValueError` with message "Unsupported hash algorithm: {algorithm}"
6. Handle both text and binary files correctly
7. Read files in chunks to efficiently handle large files
8. Import hashlib lazily inside the function to maintain click's light import policy

Example usage:
```python
import click

# Get SHA256 hash (default)
hash_val = click.utils.get_file_hash('document.txt')

# Get MD5 hash
hash_val = click.utils.get_file_hash('document.txt', 'md5')

# Get SHA1 hash
hash_val = click.utils.get_file_hash('data.bin', 'sha1')
```
