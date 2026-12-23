# Self-Referencing Symlink Detection and Recovery

## Problem

Canonical governance files can become self-referencing symlinks, making them unreachable and breaking all dependent profile-local symlinks.

## Detection

```bash
find <canonical_dir> -maxdepth 1 -type l -name "*.md" | while read link; do
    target=$(readlink "$link")
    if [ "$target" = "$link" ]; then
        echo "SELF-SYMLINK: $link"
    fi
done
```

## Recovery

1. `rm -f <canonical_path>`
2. `cp <newest_backup> <canonical_path>`
3. Re-create profile-local symlinks after canonical is a real file

## Prevention

- After governance migration, verify canonical files are real files: `find <canonical_dir> -maxdepth 1 -type l`
- When restoring a canonical file, remove the symlink first; copying onto a symlink overwrites the target instead of the link.
