"""Lessico, vincoli grammaticali e correzioni per i risultati richiesti in IT/EN."""
import re
from itertools import islice

PROMPT = "prompt"
FIRST_SENTENCES = 4  # più avanti di solito c'è il materiale, non la richiesta
LONGEST_BARE_REQUEST = 25  # parole: "logo per una pizzeria" è una richiesta, una pagina no
SHORTEST_TYPO = 4  # "mial" per "mail"; sotto le 4 lettere i vicini plausibili sono troppi
MOST_TYPOS = 2

WORD = re.compile(r"[^\W_]+")
SENTENCE_END = re.compile(r"[.!?\n:]+\s+")
PROTECTED_START = re.compile(r"^\s*(?:[\"“«`]|https?://|www\.)")
BREAK = re.compile(r"[.,;:!?\n()\"“«]")

# "crea", "creami", "creare", "potresti crearmi"
CREATE = (
    r"(?:cre|gener|prepar|realizz|svilupp|progett|disegn|elabor|organizz|pianific|abbozz|programm|implement|invent|impost"
    r"|formul|compil|butt)(?:a|i|are|ar)(?:mi|ci)?(?:\s+gi[ùu])?"
    r"|scriv(?:i|ere|er)(?:mi|ci)?|f(?:ai|a['’]|are|ar|am|acc)(?:mi|ci|i)?|d(?:ai|a['’]|are|ar|am|acc)(?:mi|ci|i)?"
    r"|redig(?:i|ere|er)(?:mi|ci)?|compon(?:i|imi)|comporre|costrui(?:sci|scimi|re|rmi)|propon(?:i|imi)|proporre|produc(?:i|imi)"
    r"|produrre|stend(?:i|ere)|scriva|faccia|rediga|produca|create|write|make|generate|draft|build|prepare|design|develop|produce|compose|craft|outline"
    r"|code|implement|give|put together|come up with|set up|sketch|draw|invent|suggest|propose|plan"
)
WISH = (
    r"(?:(?:mi|ci)\s+)?(?:puoi|potresti|riesci a|riusciresti a|sapresti|aiuti a|aiuteresti a)(?:\s+aiutarmi a)?"
    r"|(?:vorrei|voglio|volevo|dovrei|devo|avrei bisogno|ho bisogno|aiutami|mi serve|mi servono|mi servirebbe|mi occorre)"
    r"(?:\s+(?:di|a|che(?:\s+(?:tu|mi))*))?"
    r"|(?:aiutami|mi aiuti|help me) (?:con|with)|(?:can|could|would|will) you(?: help me)?|(?:i(?:['’]d| would) like|i need|i want|we need|help me)(?:\s+(?:you\s+)?to)?|i have to"
)
POLITE = r"ciao|salve|buongiorno|buonasera|ehi|hey|hi|hello|ok|allora|adesso|ora|now|per favore|perfavore|per piacere|gentilmente|please"
LEAD = re.compile(
    rf"(?i)[\W_]*(?:(?:{POLITE})\b[\s,!.]*)*"
    rf"(?:(?P<wish>{WISH})\b[\s,]*)?(?:(?:{POLITE})\b[\s,]*)*"
    rf"(?:(?:mi|ci)\s+)?(?:(?P<verb>{CREATE})(?!\w)\s*(?:(?:me|us|per me|per noi|for me)\b\s*)?)?"
)
# L'operazione sul testo prevale sui verbi che compaiono nel materiale incollato.
TRANSFORM = re.compile(
    r"(?i)(?:traduc\w+|tradurr\w*|corregg\w+|rived\w+|riformul\w+|riscriv\w+|revision\w+|riassum\w+"
    r"|sintetizz\w+|analizz\w+|valut\w+|classific\w+|estrai\w*|confront\w+|legg\w+|legger\w+"
    r"|translate|rewrite|correct|review|proofread|edit|revise|shorten|summari[sz]e|read|analy[sz]e"
    r"|classify|evaluate|compare|extract|check|debug|fix|find|convert)\b"
)
QUESTION_START = re.compile(
    r"(?i)(?:come|che|cos['’]è|cosa|quale?|chi|quando|dove|perché|quanto|spieg\w+|descriv\w+|dimmi"
    r"|how|what|who|when|where|why|which|is|does|explain|describe|discuss|tell|show)\b"
)
CONTEXT_END = re.compile(
    r"(?i)(?:,\s*(?=(?:puoi|potresti|scrivi\w*|crea\w*|can you|could you|please|make|write|create)\b)"
    r"|\s+(?=mi (?:serve|servirebbe|occorre)\b|ho bisogno di\b|i (?:want|need)\b))"
)
# "scrivi al mio capo un'email", "write my boss an email"
TO_SOMEONE = re.compile(
    r"(?i)(?:(?:a|al|allo|alla|ai|agli|alle|per)\s+(?:(?:il|la|i|le|un|una)\s+)?(?:mi[oaei]+\s+|nostr[oaie]\s+)?\w+\s+(?=un['’\s]|un[ao]\s|l['’a]|il\s)"
    r"|(?:my|our|the)\s+\w+\s+(?=an?\s))"
)
# Quello che sta tra "prompt" e ciò che il prompt dovrà creare
ASSISTANT = (
    r"chat\s?gpt|gpt[\w.-]*|claude|gemini|copilot|perplexity|grok|deepseek|mistral|llama|un['’]?\s?(?:ia|ai|chatbot|llm)"
    r"|un['’]intelligenza artificiale|an? (?:ai|llm|chatbot)(?: model)?|midjourney|dall-?e|stable diffusion|flux|ideogram"
    r"|firefly|nano banana|sora|veo|kling|runway"
)
INSIDE = re.compile(
    r"(?i)[\s,:]*(?:(?:ben |molto |very )?(?:efficace|dettagliat[oa]|perfett[oa]|ottim[oa]|professionale"
    r"|specific[oa]|precis[oa]|complet[oa]|migliore|ideale|avanzat[oa]|in (?:inglese|italiano|english|italian))\s+){0,3}"
    rf"(?:(?:per|da (?:dare|usare|incollare)(?: a| in| su| con)?|for|to (?:give to|use (?:in|with)))\s+(?:{ASSISTANT})\b[\s,]*)?"
    r"(?:(?:per|che|da|di|d['’]|for|to|that|which)\b\s*)?"
    r"(?:(?:possa|mi|ti|ci|faccia|aiuti a|aiuta a|helps?(?: me)?(?: to)?|can|will|far)\s+)*"
    r"(?:(?:cre|gener|prepar|realizz|svilupp|progett|disegn|elabor|scriv|redig|compon|produ|costru|ott[ei]n|f(?=ar|acc)"
    rf"|creat|writ|generat|mak|draft|build|design|develop|compos|craft|get)\w*\s+(?:a\s+(?:{ASSISTANT})\s+)?)?"
)
_WITH_TOOL = r"(?i)(?:\b(?:per|con|di|su|for|with|in|on)\s+)?\b(?:%s)\b"
IMAGE_TOOL = re.compile(
    _WITH_TOOL % r"midjourney|dall-?e|stable diffusion|flux|ideogram|firefly|nano banana|gpt-?image"
)
VIDEO_TOOL = re.compile(_WITH_TOOL % "sora|veo|kling|runway|seedance")
# "Il report è pronto, correggilo" comincia con un nome, ma non chiede di creare niente
NOT_A_WISH = re.compile(
    r"(?i)\b(?:è|sono|era|ha|hanno|ho|correggi\w*|riassumi\w*|traduci\w*|migliora\w*|analizza\w*|is|are|was|has|have"
    r"|fix|summari[sz]e|translate|improve|analy[sz]e)\b"
)
BEFORE_PURPOSE = re.compile(r"\s*(?:\w+\s+){0,2}?(?=(?:per|di|for|of)\b)")

DETERMINERS = frozenset(
    "un uno una il lo la l i gli le dei degli delle del dello della dell alcuni alcune qualche altro altra altri altre"
    " mio mia miei mie nostro nostra questo questa due tre quattro cinque sei sette otto nove dieci"
    " a an the some another my our one two three four five six seven eight nine ten several few".split()
)
OF = frozenset("di d per del dello della dei degli delle of for".split())
DRAFTS = frozenset(
    "bozza bozze modello modelli template esempio esempi facsimile versione serie insieme set raccolta paio struttura"
    " scaletta traccia indice draft drafts example examples sample samples version series collection couple structure"
    " outline skeleton".split()
)
WORDING = frozenset("testo testi contenuto contenuti text texts wording content".split())
STOPS = {
    "it": frozenset(
        "per su sul sullo sulla sui sugli sulle di d del dello della dell dei degli delle da dal dalla dall con che in nel"
        " nella nei a al allo alla all ai agli alle dove quando se come e o".split()
    ),
    "en": frozenset(
        "for about on of to that which with in using from by where as at and or explaining describing covering based"
        " containing regarding comparing promoting announcing asking inviting thanking titled".split()
    ),
}
SPARE_WORDS = {"it": 3, "en": 6}  # aggettivi prima del nome; in inglese anche altri nomi

WRITING_VERB = re.compile(r"(?i)scriv|redig|write|compose|draft")
CREATING_WORDS = ("crea", "creami", "creare", "scrivi", "scrivimi", "genera", "generami", "prepara", "create", "write", "generate")


def _skip(words: list[tuple[str, int, int]], index: int, skipped: frozenset[str]) -> int:
    while index < len(words) and (words[index][0] in skipped or words[index][0].isdigit()):
        index += 1
    return index


def _after(pattern: re.Pattern, request: str, position: int) -> int:
    match = pattern.match(request, position)
    return match.end() if match else position


def _sentence_starts(request: str) -> list[int]:
    ends = islice(SENTENCE_END.finditer(request), FIRST_SENTENCES - 1)
    return [0, *(match.end() for match in ends)]


def is_typo(word: str, right: str) -> bool:
    """Una lettera in più, in meno, sbagliata oppure due scambiate; la prima deve essere giusta."""
    if word == right or word[0] != right[0] or abs(len(word) - len(right)) > 1:
        return False
    start = 0
    while start < min(len(word), len(right)) and word[start] == right[start]:
        start += 1
    end = 0
    while end < min(len(word), len(right)) - start and word[-1 - end] == right[-1 - end]:
        end += 1
    wrong, missing = word[start: len(word) - end], right[start: len(right) - end]
    return max(len(wrong), len(missing)) <= 1 or (len(wrong) == 2 and wrong == missing[::-1])
