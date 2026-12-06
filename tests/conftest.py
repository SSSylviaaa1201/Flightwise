import os
import tempfile
os.environ['APP_RUNTIME_DIR']=tempfile.mkdtemp(prefix='flightwise-tests-')
os.environ['JWT_SECRET']='test-only-secret-never-use-for-deployment-2026'
