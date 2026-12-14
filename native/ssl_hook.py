"""Select the bundled CA store before aiohttp initializes TLS."""

import os
import certifi

os.environ["SSL_CERT_FILE"] = certifi.where()

# Verify the bundled libraries offline.
if os.environ.pop("OPENVACMAP_CHECK_LIBS", None) == "1":
    import ssl
    import sys
    from pathlib import Path
    from Crypto.Cipher import AES
    from Cryptodome.Cipher import AES as AESX

    ca_file = Path(certifi.where()).resolve()
    if not ca_file.is_relative_to(Path(sys._MEIPASS).resolve()):
        raise RuntimeError("The CA bundle is missing from this build")
    if not ssl.create_default_context().cert_store_stats()["x509_ca"]:
        raise RuntimeError("Could not load root certificates")
    for cipher in (AES, AESX):
        cipher.new(bytes(16), cipher.MODE_ECB).encrypt(bytes(16))
    # Exercise the codec used by the first status request, including its
    # dependencies. The synthetic packet stays in process memory.
    from roborock.protocol import create_mqtt_encoder, create_mqtt_decoder
    from roborock.protocols.v1_protocol import decode_rpc_response
    from roborock.roborock_message import RoborockMessage, RoborockMessageProtocol
    test_key = "0123456789abcdef"
    response = RoborockMessage(protocol=RoborockMessageProtocol.RPC_RESPONSE,
        payload=br'{"dps":{"102":"{\"id\":12345,\"result\":[{\"state\":8,\"battery\":66,\"error_code\":0}]}"}}')
    wire = create_mqtt_encoder(test_key)(response)
    received, = create_mqtt_decoder(test_key)(wire)
    if decode_rpc_response(received).data != [{"state": 8, "battery": 66, "error_code": 0}]:
        raise RuntimeError("Could not decode the sample S8 status")
    import struct
    from roborock.devices.traits.v1.map_content import MapContentTrait
    test_map = struct.pack("<2sHIHHII", b"rr", 20, 28, 1, 0, 0, 0)
    test_map += struct.pack("<HHIIIII", 2, 24, 4, 110, 150, 2, 2) + bytes([135, 255, 1, 0])
    parsed = MapContentTrait().converter.parse_map_content(test_map)
    if not parsed.image_content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("Could not read the sample S7 map")
