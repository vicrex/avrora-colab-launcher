PUBLIC_KEY = "-----BEGIN PUBLIC KEY-----\nMIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAmr5sLPO/tzfY35eqYlcB\n7vLTqP1MBKVPe533ncbUG+p0Q/EarJaD8Lb4PYQY9QZY9Mgc8mhlKC7CNqtzkyQu\nM4M+7zN0iBrqH2W0MSXKuHyOphwS2g0sTf+qpMfG7BCvZMmXfwViNqv9Mf/h49YY\n0QhT80tLq1zyOz8ZgZk5EA3o+LSMWMymJluhqsQQq2jf0IYAhOujr/mAuGi/7t5n\nXzRiFfGlgmPh95ceWxvF8Mzjsap1C95BN68AukH0M2X3j8GVihsT83WITVAaNLwo\nZS/gE/5RHe6Lwz4TQ2tlCz3SLw+37xYwFFNHeQQRs6dLCZg+xB87EbsyYwgd08qL\n63zBYZiGCFMzCCijnk8ezp1BKsp37Z3r9ZZrux98RKTzOCUX/bLIrgXg13wHDhL0\nJQx0MdG+HI0IxKBvdXSvh4Wo91BotEuq/ahPw4VZxzA0pp7KVUAv8/Rr/+22TOad\nYk0QNT0YSOv+HlUtvrspqUkoOM9ANiE7UAvIVfE9lGUjAgMBAAE=\n-----END PUBLIC KEY-----"

import hashlib,json,os,struct,zipfile,base64,shutil
from pathlib import Path
from cryptography.hazmat.primitives import serialization,hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
def encrypt(source,dest):
    pub=serialization.load_pem_public_key(PUBLIC_KEY.encode("ascii"))
    k=os.urandom(32);nonce=os.urandom(12)
    wrapped=pub.encrypt(k,padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
    e=Cipher(algorithms.AES(k),modes.GCM(nonce)).encryptor()
    with Path(source).open("rb") as f,Path(dest).open("wb") as w:
        w.write(b"PSYAIE01"+struct.pack(">H",len(wrapped))+wrapped+nonce)
        for x in iter(lambda:f.read(8*1024*1024),b""):w.write(e.update(x))
        w.write(e.finalize());w.write(e.tag)
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def split_export(path):
    parts=[]
    with Path(path).open("rb") as f:
        for i,data in enumerate(iter(lambda:f.read(64*1024*1024),b"")):
            name=f"v3.part{i:03d}";Path("/content",name).write_bytes(data)
            parts.append(dict(name=name,size=len(data),sha256=hashlib.sha256(data).hexdigest()))
    return dict(parts=parts,size=Path(path).stat().st_size,sha256=sha(path))
