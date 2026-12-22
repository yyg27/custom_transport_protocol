from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes, padding, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
import os
import base64


#key exchange: each side sends its X25519 public key, both derive the same AES key
def public_key_b64(private_key: X25519PrivateKey) -> str:
    raw = private_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode('utf-8')


def derive_aes_key(private_key: X25519PrivateKey, peer_public_b64: str) -> bytes:
    peer = X25519PublicKey.from_public_bytes(base64.b64decode(peer_public_b64))
    shared = private_key.exchange(peer)
    return HKDF(algorithm=hashes.SHA256(), length=16, salt=None, info=b'ctp aes-128 key').derive(shared)

class AESEncryption:
    def __init__(self, key: bytes = None):
        ##key is 16 bytes for AES-128
        if key is None:
            self.key = os.urandom(16)  #128-bit key
        else:
            if len(key) != 16:
                raise ValueError("Key must be 16 bytes for AES-128")
            self.key = key
    
    def encrypt(self, plaintext: bytes) -> bytes:
        #generate random IV
        iv = os.urandom(16)
        
        padder = padding.PKCS7(128).padder()
        padded_data = padder.update(plaintext) + padder.finalize()
        
        #encrypt
        cipher = Cipher(
            algorithms.AES(self.key),
            modes.CBC(iv),
            backend=default_backend()
        )
        encryptor = cipher.encryptor()
        ciphertext = encryptor.update(padded_data) + encryptor.finalize()
        
        return iv + ciphertext
    
    def decrypt(self, data: bytes) -> bytes:

        if len(data) < 16:
            raise ValueError("Data too short (need at least IV)")
        
        iv = data[:16]
        ciphertext = data[16:]
        
        #decrypt
        cipher = Cipher(
            algorithms.AES(self.key),
            modes.CBC(iv),
            backend=default_backend()
        )
        decryptor = cipher.decryptor()
        padded_plaintext = decryptor.update(ciphertext) + decryptor.finalize()
        
        unpadder = padding.PKCS7(128).unpadder()
        plaintext = unpadder.update(padded_plaintext) + unpadder.finalize()
        
        return plaintext
    

class SimpleXOR:
    
    def __init__(self, key: bytes = b'secretkey'):
        self.key = key
    
    def xor(self, data: bytes) -> bytes:
        result = bytearray()
        key_len = len(self.key)
        
        for i, byte in enumerate(data):
            result.append(byte ^ self.key[i % key_len])
        
        return bytes(result)
    
    def encrypt(self, data: bytes) -> bytes:
        return self.xor(data)
    
    def decrypt(self, data: bytes) -> bytes:
        return self.xor(data)


#test code
if __name__ == "__main__":
    print("### Encryption Tests ###\n")
    
    #test1
    print("Test 1: AES-128-CBC")
    aes = AESEncryption()
    
    plaintext = b"Hello, this is a secret message!"
    print(f"Plaintext: {plaintext}")
    
    encrypted = aes.encrypt(plaintext)
    print(f"Encrypted ({len(encrypted)} bytes): {encrypted.hex()[:60]}...")
    
    decrypted = aes.decrypt(encrypted)
    print(f"Decrypted: {decrypted}")
    print(f"Match: {plaintext == decrypted}\n")
    
    #test2
    print("Test 2: Key exchange")
    a, b = X25519PrivateKey.generate(), X25519PrivateKey.generate()
    key_a = derive_aes_key(a, public_key_b64(b))
    key_b = derive_aes_key(b, public_key_b64(a))
    decrypted2 = AESEncryption(key_b).decrypt(AESEncryption(key_a).encrypt(b"Another message"))
    print(f"Same key: {key_a == key_b}, cross-decrypt: {decrypted2}\n")
    
    #test3
    print("Test 3: XOR obfuscation")
    xor = SimpleXOR(b"mykey123")
    
    data = b"This is XOR test"
    print(f"Original: {data}")
    
    xor_encrypted = xor.encrypt(data)
    print(f"XOR encrypted: {xor_encrypted.hex()}")
    
    xor_decrypted = xor.decrypt(xor_encrypted)
    print(f"XOR decrypted: {xor_decrypted}")
    print(f"Match: {data == xor_decrypted}")