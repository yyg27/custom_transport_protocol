#!/usr/bin/env python3

import os
import socket
import sys
import time
import logging
from threading import Thread

from transport import TransportProtocol
from application import (
    ApplicationProtocol, Mode, MessageType,
    create_ack_message
)
from carrier import DirectCarrier, HTTPSCarrier
import config

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL),
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)


class MessagingServer:
    def __init__(self, host='', port=5000, mode=Mode.DEFAULT):
        self.host = host
        self.port = port
        self.mode = mode
        self.sock = None
        self.tp = TransportProtocol(timeout=config.TIMEOUT, max_retries=config.MAX_RETRIES)
        self.running = False
        self.clients = {}  #addr -> app_protocol
        
        #carrier layer
        self.carrier = None
        self.use_https = mode in [Mode.OBFS, Mode.SECURE_OBFS]
        
    def start(self):
        try:
            if self.use_https:
                #HTTPS mode
                logger.info("Starting in OBFS mode (HTTPS carrier)")
                self.carrier = HTTPSCarrier(mode='server')
                
                #use HTTPS port
                https_port = getattr(config, 'HTTPS_PORT', 5443)
                cert_file = getattr(config, 'HTTPS_CERT_FILE', 'server.crt')
                key_file = getattr(config, 'HTTPS_KEY_FILE', 'server.key')
                
                if os.path.exists(cert_file) and os.path.exists(key_file):
                    self.carrier.start_server(host=self.host, port=https_port, handler=self.handle_message,
                                              certfile=cert_file, keyfile=key_file)
                else:
                    logger.warning(f"{cert_file}/{key_file} not found, using a temporary self-signed certificate")
                    self.carrier.start_server(host=self.host, port=https_port, handler=self.handle_message)
                
                self.port = https_port
            else:
                #direct UDP mode
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.sock.bind((self.host, self.port))
                self.carrier = DirectCarrier(self.sock)
            
            self.running = True
            
            logger.info(f"=" * 60)
            logger.info(f"Server started on {self.host}:{self.port}")
            logger.info(f"Mode: {self.mode.value.upper()}")
            if self.mode in [Mode.SECURE, Mode.SECURE_OBFS]:
                logger.info("Encryption: AES-128, a new key per client (X25519 key exchange)")
            if self.use_https:
                logger.info(f"Carrier: HTTPS (OBFS mode)")
            else:
                logger.info(f"Carrier: Direct UDP")
            logger.info(f"=" * 60)
            logger.info("Waiting for clients... (Ctrl+C to stop)")
            
            self.listen()
            
        except Exception as e:
            logger.error(f"Failed to start server: {e}")
            sys.exit(1)
    
    def listen(self):
        while self.running:
            try:
                if self.use_https:
                    #the HTTPS carrier calls handle_message from its own thread
                    time.sleep(1)
                    continue
                
                result = self.tp.tp_recv(self.sock, buffer_size=config.BUFFER_SIZE)
                if not result:
                    continue
                payload, addr = result
                
                reply = self.handle_message(payload, addr)
                if reply and not self.tp.tp_send(self.sock, reply, addr):
                    logger.error(f"[{addr}] Failed to send response")
                    
            except KeyboardInterrupt:
                logger.info("\nShutting down server...")
                self.running = False
                break
            except Exception as e:
                logger.error(f"Error in listen loop: {e}")
    
    def handle_message(self, payload: bytes, addr):
        """Handle one client packet, return the reply bytes or None."""
        try:
            #get or create app protocol for this client
            if addr not in self.clients:
                logger.info(f"New client: {addr}")
                client_app = ApplicationProtocol(client_id=f"client_{addr[1]}")
                client_app.set_mode(self.mode)
                self.clients[addr] = client_app
            
            client_app = self.clients[addr]
            
            #parse application message
            app_msg = client_app.parse_message(payload)
            
            logger.info(f"[{addr}] Received: {app_msg.msg_type.value}")
            
            #handle different message types
            if app_msg.msg_type == MessageType.HELLO:
                #the HELLO reply carries the key exchange, so it goes out unencrypted
                reply = client_app.prepare_message(client_app.handle_hello(app_msg))
                client_app.start_encryption()
                return reply
                
            elif app_msg.msg_type == MessageType.MODE_SELECT:
                return client_app.prepare_message(client_app.handle_mode_select(app_msg))
                
            elif app_msg.msg_type == MessageType.MSG:
                text = client_app.handle_message(app_msg)
                print(f"\n>>> [{addr}]: {text}")
                return client_app.prepare_message(create_ack_message())
                
            elif app_msg.msg_type == MessageType.BYE:
                logger.info(f"[{addr}] Client disconnected")
                self.clients.pop(addr, None)
                self.tp.forget(addr)
            
        except Exception as e:
            logger.error(f"Error handling message from {addr}: {e}")
        return None
    
    def stop(self):
        self.running = False
        if self.carrier:
            self.carrier.close()
        if self.sock:
            self.sock.close()


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='Messaging Server')
    parser.add_argument('--port', type=int, default=config.DEFAULT_SERVER_PORT,
                       help='Server port')
    parser.add_argument('--mode', choices=['default', 'secure', 'obfs', 'secure_obfs'], 
                       default='default',
                       help='Communication mode')
    
    args = parser.parse_args()
    
    #convert mode string to Mode enum
    mode_map = {
        'default': Mode.DEFAULT,
        'secure': Mode.SECURE,
        'obfs': Mode.OBFS,
        'secure_obfs': Mode.SECURE_OBFS
    }
    mode = mode_map[args.mode]
    
    server = MessagingServer(port=args.port, mode=mode)
    server.start()


if __name__ == '__main__':
    main()