import re
import unicodedata


def _limpar_texto(texto, max_len):
    if not texto:
        return ''
    normalizado = unicodedata.normalize('NFKD', str(texto))
    sem_acentos = normalizado.encode('ascii', 'ignore').decode('ascii')
    limpo = re.sub(r'[^A-Za-z0-9 .\-]', '', sem_acentos).strip().upper()
    return limpo[:max_len]


def _tlv(tag, valor):
    val_str = str(valor)
    return f"{tag}{len(val_str):02d}{val_str}"


def _crc16_ccitt(payload):
    crc = 0xFFFF
    for byte in payload.encode('utf-8'):
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def gerar_pix_copia_e_cola(chave_pix, valor, nome_recebedor='AVALIAPRO', cidade='POA', txid='AVALIAPRO'):
    chave = (chave_pix or '').strip()
    if not chave:
        return ''

    nome = _limpar_texto(nome_recebedor, 25) or 'AVALIAPRO'
    cidade_limpa = _limpar_texto(cidade, 15) or 'POA'
    txid_limpo = re.sub(r'[^A-Za-z0-9]', '', str(txid or 'AVALIAPRO'))[:25] or 'AVALIAPRO'

    gui = _tlv('00', 'br.gov.bcb.pix')
    chave_tlv = _tlv('01', chave)
    merchant_account_info = _tlv('26', f"{gui}{chave_tlv}")

    valor_float = float(valor or 0)
    valor_fmt = f"{valor_float:.2f}" if valor_float > 0 else None

    additional_data = _tlv('05', txid_limpo)

    payload_sem_crc = (
        _tlv('00', '01')
        + merchant_account_info
        + _tlv('52', '0000')
        + _tlv('53', '986')
        + (_tlv('54', valor_fmt) if valor_fmt else '')
        + _tlv('58', 'BR')
        + _tlv('59', nome)
        + _tlv('60', cidade_limpa)
        + _tlv('62', additional_data)
        + '6304'
    )

    crc = _crc16_ccitt(payload_sem_crc)
    return f"{payload_sem_crc}{crc}"