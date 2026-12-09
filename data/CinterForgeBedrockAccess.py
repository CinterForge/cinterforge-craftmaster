"""Compatibility entrypoint: native Bedrock access is owned by ServerSDK."""
from pathlib import Path
_owner = Path(__file__).resolve().parents[2]/'CinterForgeServer/ServerSDK/Bedrock/CinterForgeBedrockAccess.py'
if not _owner.is_file():
    raise ImportError('ServerSDK Bedrock access source missing: '+str(_owner))
exec(compile(_owner.read_bytes(), str(_owner), 'exec'), globals())
