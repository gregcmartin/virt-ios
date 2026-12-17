"""Map printable US keyboard characters to QEMU chords for the local SDL viewer."""
import string

PLAIN = string.ascii_lowercase + "1234567890" + "`-=[]\\;',./"
SHIFTED = string.ascii_uppercase + "!@#$%^&*()" + '~_+{}|:"<>?'
KEYS = list(PLAIN[:36]) + ("grave_accent minus equal bracket_left bracket_right backslash "
                           "semicolon apostrophe comma dot slash").split()
CHORDS = {c:[k] for c,k in zip(PLAIN,KEYS)}
CHORDS.update({c:['shift',k] for c,k in zip(SHIFTED,KEYS)})
CHORDS.update({' ':['spc'],'\r':['ret'],'\t':['tab'],'\b':['backspace']})


def chords(text):
    if not 0 < len(text) <= 128 or not all(c in CHORDS for c in text):
        raise ValueError('Unsupported keyboard input. Use the virtual touchscreen.')
    return [CHORDS[c] for c in text]
