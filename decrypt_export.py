"""Decrypt an encrypted Chap Alma export using the protected BACKUP_ENCRYPTION_KEY."""
import argparse

# Importing config loads the protected local .env into the process environment.
import config  # noqa: F401
from security_utils import decrypt_file


def main():
    parser = argparse.ArgumentParser(description="Decrypt a Chap Alma .enc export.")
    parser.add_argument("encrypted_file", help="Path to a .db.enc or .xlsx.enc file")
    parser.add_argument("--output", required=True, help="Destination path for decrypted output")
    args = parser.parse_args()
    output = decrypt_file(args.encrypted_file, args.output)
    print(f"Decrypted file written to: {output}")


if __name__ == "__main__":
    main()
