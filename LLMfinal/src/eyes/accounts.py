"""Local account/profile storage. Passwords and session tokens are never stored raw."""
from contextlib import contextmanager,closing
import hashlib,hmac,json,re,secrets,sqlite3,time,uuid
from pydantic import BaseModel,ConfigDict,Field,field_validator
from .config import LOCAL,ALLERGENS
from .personalization import Profile

COOKIE_NAME='eyes_session'
SESSION_TTL=7*24*3600
PASSWORD_ITERATIONS=600_000


class AccountError(ValueError):
    def __init__(self,message,status=400):super().__init__(message);self.status=status


class Preferences(Profile):
    auto_voice:bool=True
    profile_configured:bool=False

    @field_validator('allergens')
    @classmethod
    def known_allergens(cls,values):
        if any(x not in ALLERGENS for x in values):raise ValueError('Unknown allergen')
        return list(dict.fromkeys(values))

    @field_validator('avoid_ingredients')
    @classmethod
    def bounded_ingredients(cls,values):
        if any(not x.strip() or len(x.strip())>40 for x in values):raise ValueError('Invalid ingredient')
        return list(dict.fromkeys(x.strip() for x in values))


class RegisterPayload(BaseModel):
    model_config=ConfigDict(extra='forbid')
    username:str=Field(min_length=3,max_length=24)
    password:str=Field(min_length=10,max_length=128)
    display_name:str=Field(min_length=1,max_length=24)
    preferences:Preferences=Field(default_factory=Preferences)


class LoginPayload(BaseModel):
    model_config=ConfigDict(extra='forbid')
    username:str=Field(min_length=1,max_length=24)
    password:str=Field(min_length=1,max_length=128)


class ProfilePayload(BaseModel):
    model_config=ConfigDict(extra='forbid')
    account_id:str=Field(min_length=1,max_length=40)
    display_name:str=Field(min_length=1,max_length=24)
    preferences:Preferences


@contextmanager
def database():
    LOCAL.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(LOCAL/'accounts.sqlite',timeout=15)) as db:
        db.row_factory=sqlite3.Row;db.execute('PRAGMA foreign_keys=ON')
        db.execute('CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY,username TEXT UNIQUE NOT NULL,display_name TEXT NOT NULL,password_hash TEXT NOT NULL,preferences TEXT NOT NULL,created REAL NOT NULL,updated REAL NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS auth_sessions (token_hash TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,expires REAL NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS auth_limits (key TEXT PRIMARY KEY,count INTEGER NOT NULL,reset REAL NOT NULL)')
        db.execute("CREATE TABLE IF NOT EXISTS account_controls (user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,role TEXT NOT NULL DEFAULT 'user',disabled INTEGER NOT NULL DEFAULT 0)")
        yield db;db.commit()


def hash_password(password,salt=None):
    salt=salt or secrets.token_bytes(16)
    digest=hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),salt,PASSWORD_ITERATIONS)
    return f'pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}'


def verify_password(password,encoded):
    try:
        algorithm,iterations,salt,expected=encoded.split('$');iterations=int(iterations)
        if algorithm!='pbkdf2_sha256' or not 100_000<=iterations<=2_000_000:return False
        actual=hashlib.pbkdf2_hmac('sha256',password.encode('utf-8'),bytes.fromhex(salt),iterations).hex()
        return hmac.compare_digest(actual,expected)
    except (ValueError,TypeError):return False


_DUMMY_HASH=hash_password('dummy-account-password',salt=b'eyes-dummy-salt!!')


def _display_name(value):
    value=value.strip()
    if not value or len(value)>24:raise AccountError('이름 또는 별명은 1~24자로 입력해 주세요.')
    return value


def _public(row):
    return {'id':row['id'],'username':row['username'],'display_name':row['display_name'],
            'role':row['role'] if 'role' in row.keys() else 'user',
            'preferences':Preferences.model_validate_json(row['preferences']).model_dump()}


PUBLIC_SELECT="SELECT u.*,COALESCE(c.role,'user') AS role,COALESCE(c.disabled,0) AS disabled FROM users u LEFT JOIN account_controls c ON c.user_id=u.id"


def _limit_key(scope,identity):return hashlib.sha256((scope+':'+identity).encode()).hexdigest()


def _check_limit(db,key,maximum):
    row=db.execute('SELECT count,reset FROM auth_limits WHERE key=?',(key,)).fetchone()
    if row and row['reset']>time.time() and row['count']>=maximum:raise AccountError('시도가 많아요. 잠시 후 다시 시도해 주세요.',429)


def _increment(db,key,window):
    now=time.time();row=db.execute('SELECT count,reset FROM auth_limits WHERE key=?',(key,)).fetchone()
    count,reset=(row['count']+1,row['reset']) if row and row['reset']>now else (1,now+window)
    db.execute('INSERT OR REPLACE INTO auth_limits VALUES (?,?,?)',(key,count,reset))


def _new_session(db,user_id):
    token=secrets.token_urlsafe(32);digest=hashlib.sha256(token.encode()).hexdigest()
    db.execute('DELETE FROM auth_sessions WHERE expires<=?',(time.time(),))
    db.execute('INSERT INTO auth_sessions VALUES (?,?,?)',(digest,user_id,time.time()+SESSION_TTL))
    return token


def register(payload:RegisterPayload,address='local'):
    username=payload.username.strip().casefold();display=_display_name(payload.display_name)
    if not re.fullmatch(r'[a-z0-9_]{3,24}',username):raise AccountError('아이디는 영문 소문자·숫자·밑줄 3~24자로 입력해 주세요.')
    if not payload.password.strip():raise AccountError('공백만으로 된 비밀번호는 사용할 수 없어요.')
    with database() as db:
        key=_limit_key('register',address);_check_limit(db,key,10)
        if db.execute('SELECT id FROM users WHERE username=?',(username,)).fetchone():raise AccountError('이미 사용 중인 아이디입니다.',409)
        password_hash=hash_password(payload.password);now=time.time();user_id=uuid.uuid4().hex
        try:db.execute('INSERT INTO users VALUES (?,?,?,?,?,?,?)',(user_id,username,display,password_hash,json.dumps(payload.preferences.model_dump(),ensure_ascii=False),now,now))
        except sqlite3.IntegrityError:raise AccountError('이미 사용 중인 아이디입니다.',409) from None
        _increment(db,key,3600);token=_new_session(db,user_id);user=_public(db.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone())
    return user,token


def login(payload:LoginPayload,address='local'):
    username=payload.username.strip().casefold();failed=False
    with database() as db:
        key=_limit_key('login',address+':'+username);_check_limit(db,key,5)
        ip_key=_limit_key('login-address',address);_check_limit(db,ip_key,20)
        row=db.execute(PUBLIC_SELECT+' WHERE u.username=?',(username,)).fetchone()
        valid=verify_password(payload.password,row['password_hash'] if row else _DUMMY_HASH)
        if not row or not valid or row['disabled']:
            _increment(db,key,300);_increment(db,ip_key,300);failed=True
        else:
            db.execute('DELETE FROM auth_limits WHERE key IN (?,?)',(key,ip_key))
            token=_new_session(db,row['id']);user=_public(row)
    if failed:raise AccountError('아이디 또는 비밀번호를 확인해 주세요.',401)
    return user,token


def get_session(token):
    if not token or len(token)>200:return None
    digest=hashlib.sha256(token.encode()).hexdigest()
    with database() as db:
        row=db.execute(PUBLIC_SELECT+' JOIN auth_sessions s ON s.user_id=u.id WHERE s.token_hash=? AND s.expires>? AND COALESCE(c.disabled,0)=0',(digest,time.time())).fetchone()
        return {'user':_public(row),'session_id':digest} if row else None


def logout(token):
    if not token:return
    with database() as db:db.execute('DELETE FROM auth_sessions WHERE token_hash=?',(hashlib.sha256(token.encode()).hexdigest(),))


def update_profile(user_id,display_name,preferences:Preferences):
    display_name=_display_name(display_name)
    with database() as db:
        db.execute('UPDATE users SET display_name=?,preferences=?,updated=? WHERE id=?',(display_name,json.dumps(preferences.model_dump(),ensure_ascii=False),time.time(),user_id))
        row=db.execute(PUBLIC_SELECT+' WHERE u.id=?',(user_id,)).fetchone()
        if not row:raise AccountError('로그인이 만료됐어요. 다시 로그인해 주세요.',401)
        return _public(row)
