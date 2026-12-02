"""Como um nome de pessoa se escreve, venha ele de onde vier.

As listas das instituicoes chegam em CAIXA ALTA — e o padrao da secretaria que
digitou — e o cadastro na mao chega como a pessoa teclou naquele minuto. Sem um
lugar so que decida a grafia, a mesma tela mostra "MARIA DAS GRACAS" ao lado de
"joao pedro", e a lista fica ilegivel.

Entao a grafia se decide na ENTRADA, e nao em cada tela: assim o cartao de
agradecimento, a planilha exportada, a mensagem do WhatsApp e a lista falam do
mesmo jeito sem nenhuma delas precisar lembrar disso.

A caixa e refeita sempre, nunca so quando o nome parece gritado. Consertar so o
CAPS deixaria "joao pedro" como estava, e "sempre capitalizado" e o que se
espera de uma lista de nomes.
"""

import re
import unicodedata
from difflib import SequenceMatcher

# Ligadores de nome portugues, que vao em minuscula no meio do nome ("Maria das
# Gracas", nunca "Maria Das Gracas"). Os estrangeiros entram porque sobrenome
# de familia imigrante aparece nas listas: "van Gogh", "di Pietro".
LIGADORES = frozenset({
    "de", "da", "do", "das", "dos", "e",
    "di", "du", "del", "della", "dalla", "la", "le",
    "van", "von", "der", "den", "y",
})

# Um bloco de letras dentro da palavra. Separar assim, em vez de usar title(),
# e o que faz "ana-maria" virar "Ana-Maria" e "d'avila" virar "D'Avila": os dois
# lados do hifen e do apostrofo sao nomes, e cada um comeca com maiuscula.
LETRAS = re.compile(r"[^\W\d_]+")


def _palavra(palavra: str) -> str:
    return LETRAS.sub(lambda m: m.group(0).capitalize(), palavra.lower())


def nome_proprio(nome: str | None) -> str:
    """"MARIA DAS GRACAS  SILVA" -> "Maria das Gracas Silva".

    Tambem junta os espacos repetidos e tira os das pontas — era o que os
    pontos de gravacao ja faziam com `" ".join(nome.split())`, e continua
    acontecendo aqui para que trocar um pelo outro nao perca nada.
    """
    palavras = (nome or "").split()
    if not palavras:
        return ""

    # A primeira palavra e sempre maiuscula, mesmo sendo um ligador: existe
    # quem se chame so "Da Silva" na lista, e "da Silva" pareceria erro.
    return " ".join(
        palavra.lower() if i and palavra.lower() in LIGADORES else palavra
        for i, palavra in enumerate(_palavra(p) for p in palavras)
    )


def _chave(nome: str | None) -> list[str]:
    """As palavras que identificam um nome: minusculas, sem acento e sem os
    ligadores. "Jose  da SILVA" e "jose silva" viram as mesmas."""
    sem_acento = unicodedata.normalize("NFKD", nome or "")
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return [p for p in LETRAS.findall(sem_acento.lower()) if p not in LIGADORES]


NUMEROS = re.compile(r"\d+")


def _numeros(nome: str | None) -> list[str]:
    """Os numeros do nome, sem zero a esquerda: "Padrinho Fraternos 07" -> ["7"].

    A chave do nome so olha letras, e por ela "Padrinho Fraternos 1" e
    "Padrinho Fraternos 2" eram o mesmo nome: o lote do grupo Fraternos
    (27/11/2026) juntou quinze pessoas num padrinho so. Numero diferente e
    outra pessoa.
    """
    return [n.lstrip("0") or "0" for n in NUMEROS.findall(nome or "")]


def mesmo_nome(a: str | None, b: str | None) -> bool:
    """O mesmo nome depois de tirar acento, caixa, espacos e "da/de/dos".

    Os numeros do nome tambem tem de bater (ver `_numeros`)."""
    ka, kb = _chave(a), _chave(b)
    return bool(ka) and ka == kb and _numeros(a) == _numeros(b)


def primeiro_nome_igual(a: str | None, b: str | None) -> bool:
    """O mesmo primeiro nome, escrito igual (sem acento e caixa), e os mesmos
    numeros. Rigido de proposito: so vale junto com o mesmo contato, quando
    ja e quase certo que e a mesma pessoa ("Herlon Mourao" e "Herlon Lopes
    Mourao Filho"; "Camila" e "Camila Bristot"). "Km Solidarios 1" e "Km
    Solidarios 2" continuam outros."""
    ka, kb = _chave(a), _chave(b)
    return bool(ka) and bool(kb) and ka[0] == kb[0] and _numeros(a) == _numeros(b)


def _mesmo_primeiro_nome(a: str, b: str) -> bool:
    """O mesmo primeiro nome, aceitando o que o cadastro na pressa produz: a
    inicial ("J. Silva"), letras trocadas de lugar ("Jsoe") e uma letra a mais
    ou errada ("Mairia"). "Ana" e "Ane" ficam de fora: em nome curto, uma
    letra ja e outro nome."""
    if a == b:
        return True
    if len(a) == 1 or len(b) == 1:
        return a[0] == b[0]
    if sorted(a) == sorted(b):
        return True
    return SequenceMatcher(None, a, b).ratio() >= 0.75


def parecenca(a: str | None, b: str | None) -> float:
    """De 0 a 1, o quanto dois nomes de pessoa parecem ser o mesmo.

    Pega os tres jeitos em que o mesmo padrinho volta cadastrado de novo: com
    outra grafia ("Jose" e "Jose", acento e caixa), com um nome do meio a
    mais ou a menos ("Jose Silva" e "Jose Carlos Silva"), ou com erro de
    digitacao ("Jose Slva"). Um nome so ("Maria") nunca conta como parecido:
    seria parecido com metade da lista. Nem dois nomes que so dividem os
    sobrenomes: parente nao e o mesmo padrinho.
    """
    ka, kb = _chave(a), _chave(b)
    if len(ka) < 2 or len(kb) < 2:
        return 0.0
    # "Padrinho Fraternos 1" e "Padrinho Fraternos 2": outra pessoa.
    if _numeros(a) != _numeros(b):
        return 0.0
    if ka == kb:
        return 1.0
    # Primeiro nome diferente e outra pessoa, por mais sobrenome que dividam:
    # "Lena Pontes Santos" e "Tania Pontes dos Santos" sao da mesma familia,
    # nao o mesmo padrinho. Comparar o nome inteiro de uma vez dava 0,86 a
    # essas duas, porque os sobrenomes pesam mais que o nome.
    if not _mesmo_primeiro_nome(ka[0], kb[0]):
        return 0.0
    curto, longo = sorted((ka, kb), key=len)
    # O nome mais curto inteiro dentro do mais longo, com o mesmo primeiro e
    # o mesmo ultimo nome: e a mesma pessoa com o nome do meio omitido.
    if set(curto) <= set(longo) and curto[0] == longo[0] and curto[-1] == longo[-1]:
        return 0.95
    return SequenceMatcher(None, " ".join(ka), " ".join(kb)).ratio()
