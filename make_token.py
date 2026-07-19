import sys
sys.path.insert(0, r'C:\Users\juasi\AdministracionEdificios\edificios\backend')
from datetime import timedelta
from auth import create_access_token, get_password_hash

# Generate a token for MASTER user
token = create_access_token(
    data={"sub": "MASTER", "user_id": 1, "rol": "master"},
    expires_delta=timedelta(hours=24)
)
print("TOKEN:", token)
print()
print("Password hash for 'admin123':", get_password_hash("admin123"))
