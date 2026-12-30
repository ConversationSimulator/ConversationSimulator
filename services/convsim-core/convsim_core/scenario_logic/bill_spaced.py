# SPDX-License-Identifier: Apache-2.0
"""What a sentence written with spaces orders, takes back or only mentions.

Spanish, English, French and German say what is wanted before the name ("me
pones un cortado"), so each item is read by the words that lead up to it.
They are taken off one by one from the name outwards: how many, the article,
then anything that changes nothing ("también", "por favor", "para mí"), until
a word says what is done with the item, or the clause ends. A word that is not
known ends the reading, and the item is only named: "mi madre hace una tarta"
orders no cake, whatever "hace" means.

What follows the name can still turn it round: "el zumo no lo quiero", "un
cruasán, ¿cuánto cuesta?", "un zumo de manzana".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, List, Mapping, Match, Optional, Sequence, Tuple

from . import patterns as re
from .bill_families import PUT_BACK, WHAT_IS_LEFT, SoFar, put_back, takes_milk, with_families
from .bill_names import (
    BACK, CLEAR, DECLINE, DROP, HOW_MANY, INSTEAD_OF_IT, KEEP, LESS, MORE, MOST_OF_ONE, NAME, NO, NOT_SOLD, NUMBER,
    ONE_PERSON, PEOPLE, QUANTITIES, SET, TAKE, WAIT, WANT, WHAT, WHICH, YES, Heard, Loose, Named, Said, is_plural,
)
from .model import Order, OrderItem
from .text import fold

# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------

def _any(*words: str) -> str:
    """The words, longest first, as one alternation: plain words and phrases, not patterns."""
    split = [word for group in words for word in group.split("|")]
    assert not any(set(word) & set("()?[]") for word in split), split
    return "(?:" + "|".join(sorted(split, key=len, reverse=True)) + ")"


def _ends(pattern: str) -> re.Pattern[str]:
    """``pattern`` as the last words of a lead, which ends in a space."""
    return re.compile(rf"(?<![a-z0-9']){pattern} $")


def _starts(pattern: str) -> re.Pattern[str]:
    """``pattern`` as the first words after a name: the text opens with a space."""
    return re.compile(rf"^ {pattern}(?![a-z0-9'])")


_NUM = NUMBER
_SO_MANY = re.compile(rf"(?<![a-z0-9'])(?:un par|a couple|a pair|(?P<n>{NUMBER}))(?![a-z0-9'])")
#: More than twenty. None of them is a quantity the bill takes. ("Uno ochenta" is a price.)
_BIG = (
    r"(?:veinti[a-z]+|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa|cien|ciento|[a-z]*cient[oa]s|quinient[oa]s"
    r"|twenty (?:one|two|three|four|five|six|seven|eight|nine)|thirty|forty|fifty|sixty|seventy|eighty|ninety"
    r"|trente|quarante|cinquante|dreissig|vierzig|funfzig"
    rf"|(?:{_NUM} )?(?:mil|miles|millon(?:es)?(?: de)?|hundreds?|thousands?|millions?|cent|mille|hundert|tausend)"
    r"|\d{4,}|\d{1,3}(?:[.,]\d{3})+)"
    rf"(?: (?:y|and|et|und))?(?: {_NUM})?"
)
_BIG_BEFORE = _ends(_BIG)
_NUM_BEFORE = _ends(rf"(?P<n>{_NUM})")
_DOZEN_BEFORE = re.compile(
    r"(?<![a-z0-9'])(?:"
    rf"(?:(?P<half>media|half a|une demi|ein halbes) |(?P<times>{_NUM}) )?"
    r"(?P<dozen>docenas?|dozens?|douzaines?|dutzend)(?: (?:de|of))?"
    r"|un par de|a couple(?: of)?|a pair of) $"
)
#: "Uno de los cafés", "two of the croissants".
_OF_THE = _ends(
    rf"(?P<n>{_NUM}) (?:de|of) (?:los|las|esos|esas|estos|estas|mis|tus|sus|the|those|these|my|your)"
)
#: Some, and not how many.
_SOME = _ends(
    r"(?:unos|unas|algunos|algunas|algun|alguna|varios|varias|muchos|muchas|pocos|pocas|un[oa]s cuant[oa]s|un[oa]s poc[oa]s"
    r"|un (?:punado|monton) de|some|several|many|a few|few|any|lots of|a (?:lot|bunch|handful) of|quelques|des|einige)"
)
#: "Dos o tres cruasanes", "unas cinco magdalenas": it may be the one or the other.
_ABOUT_SO_MANY = _ends(
    rf"(?:{_NUM} (?:o|u|or|ou|oder|a|to) {_NUM}|(?:entre|between) {_NUM} (?:y|and) {_NUM}"
    rf"|(?:unos|unas|mas o menos|aproximadamente|(?<!how )(?<!what )about|around|roughly) {_NUM})"
)
#: "Un cruasán o dos", "un cruasán, quizá dos."
OR_SO_MANY = re.compile(
    r"^ (?:(?:, )?(?:o|u|or|ou|oder)|,)(?P<maybe> (?:quizas?|tal vez|a lo mejor|igual|incluso|maybe|perhaps|even))?"
    rf" {_NUM}(?= (?:[,.!…?]|(?:por favor|porfa|please)|(?:gracias|thanks))| $)"
)
_MORE_BEFORE = _ends(r"(?:otr[oa]s?|mas|another|more|extra|autres?|encore|noch|weitere[nrs]?)(?: de| of)?")
_THE = _ends(
    r"(?:el|la|los|las|the|mi|mis|my|tu|tus|your|su|sus|nuestr[oa]s?|our|este|esta|estos|estas|ese|esa|esos|esas"
    r"|aquel|aquella|aquellos|aquellas|this|that|these|those|le|les|der|die|(?<!me )(?<!nos )das|den|dem|mon|ma|mes)"
)
#: The ones a number can follow: "los dos cafés", "my two teas".
_THE_MANY = _ends(r"(?:los|las|the|mis|my|tus|your|sus|nuestr[oa]s|our|es[oa]s|est[oa]s|these|those|les|die)")
#: A glass, a slice: the number before it counts the item.
CONTAINER = (
    r"(?:vasos?|vasitos?|tazas?|tacitas?|trozos?|trocitos?|pedazos?|pedacitos?|porcion(?:es)?|racion(?:es)?|rebanadas?|tapas?|tapitas?"
    r"|platos?|platitos?|copas?|jarras?|botellas?|botellin(?:es)?|unidad(?:es)?|piezas?|cups?|glass(?:es)?|pieces?"
    r"|slices?|portions?|servings?|mugs?|plates?|orders?|bottles?|tasses?|verres?|parts?|morceaux?|tranches?"
    r"|bouteilles?)"
)
_CONTAINER = _ends(rf"{CONTAINER} (?:de|of)")
_ADJECTIVE = _ends(
    r"(?:buen[oa]?|gran|ric[oa]s?|delicios[oa]s?|pequen[oa]s?|nice|good|small|large|big|hot|cold|iced|fresh"
    r"|petite?s?|grande?s?|klein(?:e[nrs]?)?|gross(?:e[nrs]?)?)"
)
_ONLY_ONE = _ends(r"(?:solo|sola|unic[oa]|single)")

# What says that an item is wanted, on top of the scenario's own frames.
_INFINITIVE = (
    r"(?:querer|tomar(?:me)?|pedir(?:me|te)?|probar|comer(?:me)?|beber(?:me)?|desayunar(?:me)?|merendar(?:me)?|almorzar|cenar"
    r"|tener|llevar(?:me)?|comprar(?:me)?|ordenar"
    r"|encargar|compartir|have|order|try|get|take|buy|eat|drink|avoir|prendre|commander|gouter|haben|nehmen"
    r"|bestellen|probieren)"
)
_ASKING = "|".join((
    # Spanish
    r"quisiera(?:mos)?|querria(?:mos)?|queria(?:mos)?|quiero|queremos|quiere|quieren",
    r"(?:me|nos) (?:pones?|pongas?|das?|des?|traes?|traigas?|sirves?|sirvas?|preparas?|prepares?|regalas?|regales?)",
    r"(?:me|nos) (?:puedes?|podrias?|puedas?) (?:poner|dar|traer|servir|preparar)",
    r"(?:puedes?|podrias?) (?:poner|dar|traer|servir|preparar)(?:me|nos)",
    r"(?:pon|ponga|da|de|trae|traiga|sirve|sirva|prepara|prepare|regala|regale)(?:me|nos)|pon|ponga|trae|traiga",
    r"(?:te|le|os|les) import(?:a|aria) (?:poner|dar|traer|servir|preparar)(?:me|nos)|(?:te |le |os )?pido",
    r"(?:me|nos) (?:tomo|tomamos)|(?:yo )?gustaria|puedo tengo",
    r"(?:voy|vamos) a|(?:vengo|venimos|he venido|hemos venido) (?:a(?: por)?|por)|tomare|pedire|probare|tomaremos|tomaria|(?:me|nos) (?:gustarian?|encantarian?|apetecen?|apetecerian?)(?: mucho)?",
    r"prefiero|preferiria|preferimos|puedo|podemos|podria(?:mos)?|puede ser|podria ser|(?:es|seria) posible",
    r"(?:me|nos) (?:llevo|llevamos|llevare|llevaria)|(?:me|nos) (?:quedo|quedare|quedamos) con",
    r"(?:anade|anada|agrega|agregue|apunta|apunte|suma)(?:me|nos)?|necesito|necesitamos|sera|seran|que sean?",
    r"(?:empiezo|empezamos|empezare) con|quiero que (?:me|nos) (?:pongas?|traigas?|des?)",
    # English
    r"(?:i'd|we'd|(?:i|we) would)(?: (?:quite|really|also|just|rather))* (?:like|love|prefer|have)(?: to)?",
    r"(?:i'll|we'll|(?:i|we) will)(?: (?:also|just))? (?:have|take|get|try|go (?:with|for))",
    r"(?:i|we)(?: (?:also|just|only|really))? (?:want|need)(?: to)?|(?:i'm|we're) (?:going to|gonna)",
    r"(?:can|could|may|might) (?:i|we)(?: (?:please|also|just))*(?: (?:have|get|order|try|take))?",
    r"(?:can|could|would|will) you(?: (?:please|also))* (?:give|get|bring|make|do)(?: (?:me|us))?",
    r"(?:give|get|bring|make) (?:me|us)|let me (?:have|get|try)|add|put me down for",
    # French
    r"je (?:voudrais|veux|prends|prendrai|prendrais|desire|souhaite)|j'aimerais|on (?:prend|voudrait)",
    r"nous (?:voudrions|prenons|prendrons)|(?:donnez|mettez|apportez|servez) (?:moi|nous)|ce sera",
    r"(?:pouvez|pourriez) vous (?:me|nous) (?:donner|mettre|apporter|servir)|puis je|je (?:peux|pourrais)",
    # German
    r"ich (?:mochte|hatte gerne?|nehme|will|bekomme|brauche)|wir (?:mochten|nehmen|hatten gerne?)",
    r"(?:kann|konnte|darf) ich|(?:geben|bringen|machen) sie (?:mir|uns)",
))
#: Of these, the ones a question asks for an item with: "¿me pones la tarta?"
_REQUEST = re.compile(
    r"^(?:me|nos|puedo|podemos|podria|puedes|puede|podrias|es posible|seria posible|can|could|may|might|would|will|puis|je (?:peux|pourrais)"
    r"|pouvez|pourriez|kann|konnte|darf)(?![a-z])"
)
#: Asks for one for somebody else: "ponle un cortado", "¿les pones un zumo?"
_ASKING_FOR_THEM = (
    r"(?:(?:le|les) (?:pones?|pongas?|das?|traes?|traigas?|sirves?|preparas?)"
    r"|(?:pon|ponga|da|trae|traiga|sirve|sirva|prepara)(?:le|les))"
)
#: "Yo tomo el cruasán", as all the clause says before the name. Anywhere else it may be a habit.
_I_TAKE = re.compile(r"(?:^|[,.!…:]) (?:(?:pues|entonces|vale|bueno|y) )*(?P<take>yo (?:tomo|pido)) $")
#: "Y si no hay, un té."
_IF_NONE = re.compile(
    r"(?<![a-z'])(?:si no (?:(?:me|te|le|os|les) )?(?:hay|quedan?|tienen?|tienes|teneis)(?: (?:ningun[oa]?|mas|nada|de es[oa]s?))?|si no(?= ,)"
    r"|if (?:(?:you|they) (?:don't|do not) have|there (?:is|are) (?:no|none|not)|there (?:isn't|aren't)|not(?= ,))"
    r"(?: (?:any|it|one|that|them|left))*)(?![a-z'])"
)
_NO_BOTHER = re.compile(r"^ (?:ningun )?(?:problema|prisa|inconveniente|remedio|otra|nadie|no|a problem|hurry|rush)(?![a-z'])")
#: "Qué tal la tarta", "mira la tarta": looked at, or asked about.
_LOOK_AT = _ends(r"(?:que tal|como (?:es|esta|estan)|mira|mire|look at)")
#: "Eso es una napolitana": what a thing is called.
_THAT_IS = _ends(
    r"(?:(?:es[oea]|est[oea]|aquello|aquella) es|(?:es[oa]s|est[oa]s) son|(?:this|that) is|(?:these|those) are)"
)
#: "Me gusta un cortado, por favor": a beginner's "I would like".
_LIKING = r"(?:me gusta|me gustan|yo gusto|i like)"
#: Missing from what was brought or read out: "falta la tostada".
_MISSING = r"(?:(?:me |nos |te )?faltan?|(?:i'm |we're )?missing)"
#: What takes an item off the bill, said before its name.
_CANCEL = (
    r"(?:(?:cancel|anul|quit|borr|retir|elimin|suprim)(?:a|as|ar|o|amos|ame|anos|ad|aria|arias|arme|arnos|en)"
    r"|(?:cancel|anul|borr|retir|elimin)(?:e|eme|emos)|quit(?:eme|emos)|que (?:me |nos )?quites?"
    r"|olvid(?:a|e|ar|emos)(?: de)?|olvid(?:ate|ese|arnos|arme) de|ya no (?:quiero|queremos|necesito)"
    r"|ya no me (?:apetece|pongas|traigas)|(?:devolver|devuelvo)|sobran?"
    r"|cancel|remove|scratch|skip|delete|leave out|forget(?: about)?|take (?:off|back)|no longer want"
    r"|annule[zr]?|enleve[zr]?|retire[zr]?|supprime[zr]?|storniere?n?|streiche?n?)"
)
#: One in place of another, before the one that goes.
_INSTEAD = (
    r"(?:en vez de|en lugar de|instead of|rather than|au lieu de|a la place de|plutot que|statt|anstatt|anstelle)"
)
_SWAP = (
    r"(?:cambi(?:a|as|e|o|ar|ame|anos|eme|amos|aria|arias|arme)|sustitu(?:ye|yes|ir|yeme)|reemplaz(?:a|as|ar|ame)"
    r"|swap|change|switch|replace|exchange|trade)"
)
#: "Cámbiamelo por", "¿me lo cambias por".
_SWAP_THAT = (
    r"(?:cambi(?:a|e|ar)(?:me|nos)?l[oa]s?|(?:me |nos )?l[oa]s? (?:cambi(?:as?|o|amos|arias?)"
    r"|(?:puedes?|puedo|podemos|podrias?|podria) cambiar)|(?:swap|change|switch) (?:it|that)) (?:por|for|to)"
)
_SWAP_FOR = r"(?:por|for|with|to|contre|gegen)"
#: Said of what was ordered or is being paid: the bill as it stands.
_PAYING = (
    r"(?:(?:me |nos |te )?(?:cobr(?:a|as|e|ar|o|ame|anos|eme|arme|arnos)|pag(?:o|ar|amos|are|arte|arle))|debo|debemos"
    r"|(?:he|hemos|habia) (?:tomado|pedido|comido|bebido)|tome|tomamos|comi|bebi|pedi|pedimos|dije|he dicho|era|eran"
    r"|fue|fueron|(?:ha|han) sido|tenia|teniamos|tengo|tenemos|deja(?:me)?|(?:i|we) (?:had|ordered|have|asked for|said)"
    r"|it was|pay(?:ing)? for|j'ai (?:pris|commande)|c'etait|ich hatte|wir hatten)"
)
#: A no with a verb of its own, for the item that follows.
_NO_WITH = (
    r"(?:(?:no|ni|nunca|tampoco)(?: ya)? (?:quiero|queremos|quiere|quieren|quisiera|queria|queriamos|necesito"
    r"|necesitamos|deseo)"
    r"(?: (?:pedir|tomar|comer|beber|desayunar|merendar|probar|mas))?"
    r"|(?:no|ni) (?:me|nos) (?:pongas?|traigas?|des?|sirvas?|pone|pones)|no (?:pongas?|traigas?|hace falta)"
    r"|(?:prefiero|preferimos|preferiria|prefeririamos|mejor) no (?:tomar|pedir|comer|beber|desayunar|merendar|probar|llevar(?:me)?)"
    r"|(?:no|nunca) (?:he|hemos|habia) pedido|(?:no|nunca) (?:pedi|pedimos)|no (?:era|eran|es|son)"
    r"|(?:no|ni) (?:voy|vamos) a (?:querer|tomar|pedir|comer|beber|desayunar|merendar|probar|llevar(?:me)?)"
    r"|(?:i|we) (?:don't|dont|do not)(?: really)? (?:want|need)|(?:don't|dont|do not) (?:want|need|give me|bring me)"
    r"|(?:i|we) (?:didn't|did not|never) (?:order|ask for|ordered|asked for)"
    r"|(?:todo|todos|everything|all) (?:menos|excepto|salvo|except(?: for)?|but)"
    r"|(?:si|yes|correcto|exacto|eso es|asi es)(?: ,)? (?:menos|excepto|salvo|except(?: for)?)|(?:paso|pasamos) de"
    r"|lo que no (?:quiero|queremos|necesito) es"
    r"|je ne veux pas|ich mochte kein(?:e[nrs]?)?)"
)
_NO_WORD = r"(?:no|not|ni|nor|neither|nunca|never|tampoco|sin|without|nada de|kein(?:e[nrs]?)?|ohne|sans|pas(?: de)?)"
#: A no right before a word that would order: "no quiero", "don't cancel".
_NOT_BEFORE = re.compile(
    r"(?<![a-z'])(?P<no>ya no|no|not|never|nunca|tampoco|ni|don't|dont|do not|doesn't|didn't|sin|without)"
    r"(?: (?:me|te|se|nos|lo|la|le|creo que|pienso que|quiero que|es que|want to|to|really))* $"
)
#: What makes a frame ask for nothing here and now: "si quiero", "cuando
#: quiero", "dice que quiere".
_NOT_FOR_NOW = re.compile(
    r"(?<![a-z'])(?:si|if|whether|cuando|when|donde|where|cuanto|how much|que pasa|wenn|quand"
    r"|(?:dice|dicen|dijo|says|said) que|(?:he|she|they) (?:say|says|said)"
    r"|igual|quizas?|tal vez|a lo mejor|puede que|casi|por poco|maybe|perhaps|might|almost|nearly|peut etre"
    r"|vielleicht)(?![a-z'])"
)
#: "¿Por qué no me pones un cruasán?" asks for one.
_WHY_NOT_ASK = re.compile(r"(?:por que no|why (?:don't|not)(?: you| we| i)?) (?:(?:me|nos) )?$")
#: Another day, or every day: "ayer tomé un cortado", "mañana quiero probar
#: la tarta", "siempre desayuno una tostada".
_ANOTHER_TIME = re.compile(
    r"(?<![a-z'])(?:ayer|anteayer|anoche|(?<!la )(?<!esta )(?<!buena )manana|pasado manana|la (?:proxima|otra) vez"
    r"|la ultima vez|otro dia|el otro dia|la semana (?:pasada|que viene)|siempre|normalmente|a veces|a menudo"
    r"|todos los dias|cada dia|de nin[oa]|en mi (?:pais|casa)|en casa|iba a|ibamos a"
    r"|yesterday|tomorrow|last (?:time|week|night|month|year)|next (?:time|week)|the other day|some other day"
    r"|usually|always|every (?:day|morning)|sometimes|at home|used to|hier|demain|la prochaine fois|d'habitude"
    r"|gestern|morgen fruh|nachstes mal|normalerweise|immer)(?![a-z'])"
)
#: "Lo de siempre: un café con leche." It is ordered now all the same.
_THE_USUAL = re.compile(r"(?<![a-z'])(?:lo (?:mismo )?de|como) siempre $")
#: "Yo pido el cortado siempre"; not "un cortado, como siempre".
_ANOTHER_TIME_AFTER = re.compile(rf"(?<!como )(?<!like )(?<!as )(?:{_ANOTHER_TIME.pattern})")
#: The same, as all that is said before a comma: "Mañana, un cortado."
_ONLY_ANOTHER_TIME = re.compile(rf"(?:^|[,;:….]) (?:(?:y|pero|and|but) )?{_ANOTHER_TIME.pattern}(?: [a-z']+)? $")

#: Words that order nothing and change nothing.
_PLEASE = r"(?:por favor|porfa|porfis|porfavor|please|s'il (?:vous|te) plait|bitte|si us plau)"
_THANKS = r"(?:muchas gracias|mil gracias|gracias|thank you|thanks|merci|danke)"
#: "If you have one": a request, only a polite one.
_POLITE_IF = (
    r"(?:si (?:puede ser|es posible|tienen|tienes|tiene|hay|queda|quedan|no (?:te|le|os) importa"
    r"|no es (?:mucha )?molestia|no es mucho pedir)|if (?:it's|that's) (?:ok|okay|alright|not too much trouble)"
    r"|cuando (?:puedas?|quieras?|puedan)|if (?:possible|you (?:have|can|don't mind)(?: (?:one|any|it))?)"
    r"|when you (?:can|get a chance))"
)
_ASIDE = _any(
    "hola|buenas|buenos dias|buenas tardes|buenas noches|buen dia|hey|hi|hello|good morning|good afternoon",
    "good evening|bonjour|bonsoir|salut|hallo|guten tag|guten morgen|guten abend|que tal|como estas|hola rosa|rosa",
    "disculpa|disculpe|oye|oiga|mira|mire|excuse me|escucha",
    "eh|ehm|em|mmm|mm|hmm|um|uh|uhm|er|ah|oh|ay|uy|huy|uf|uff|a ver|pues|bueno|vale|venga|va|ok|okay|okey|esto",
    "digamos|este|anda|hombre|jefa|jefe",
    "well|so|then|let's see|let me see|alors|ben|euh|voy a ver|vamos a ver",
    "claro|claro que si|yes|yeah|yep|sure|oui|ja|genial|perfecto|estupendo|muy bien|great|perfect|de acuerdo",
    "por supuesto|exacto|correcto|eso es|asi es|eso es todo|eso|right",
    "ahora|ahora mismo|hoy|primero|luego|despues|para empezar|to start|first|finalmente|al final|por ultimo",
    "por ahora|de momento|for now|today|entonces|creo que|yo creo que|supongo que|i think|i guess|creo",
    "yo|nosotros|para mi|por mi|para nosotros|for me|for us|pour moi|fur mich|a mi|te hago caso|me fio de ti",
    "para beber|para comer|de beber|de comer|de postre|para desayunar|de desayuno|para merendar|para tomar",
    "para picar|to drink|to eat|for dessert|to go|para llevar|para aqui|para tomar aqui|here",
    "gerne|dann|noch|doch|ademas|finally",
)
_ASIDE_BEFORE = _ends(f"(?:{_PLEASE}|{_THANKS}|{_POLITE_IF}|{_ASIDE})")
_YES_BEFORE = _ends(r"(?:si|eso si|claro que si|que si)")
#: What says outright that the order was a mistake...
SAID_WRONG = (
    r"(?:me (?:he )?(?:equivocado|equivoque|confundido|confundi)|(?:quiero|queria|quise) decir|me (?:referia|refiero|estaba refiriendo) al?|mejor dicho|digo|lo he dicho mal|he dicho mal"
    r"|(?:es|era|fue|ha sido) (?:un error|error mio|culpa mia)|(?:eso|esto) no (?:es|era)|no (?:es|era) eso|no (?:he dicho|dije|queria|quiero) eso"
    r"|i(?:'ve)? (?:made|make) a mistake|my (?:mistake|bad)|i (?:mean|meant)|i misspoke|that's (?:wrong|not right|not what i (?:want|wanted|meant|said|ordered)))"
)
#: ...or that it is to be another.
CHANGED_MIND = (
    r"(?:(?:he )?cambi(?:ado|e|o) de (?:idea|opinion|parecer)|(?:lo he pensado|pensandolo) (?:bien|mejor)|i(?:'ve| have)? changed my mind|on second thoughts?)"
)
#: Words that put right what was just said.
_FIX = (
    rf"(?:{SAID_WRONG}|lo siento(?: mucho)?|que sean?|perdon|perdona|perdone|perdoname|o sea|o mejor|mejor|es decir|espera|espere"
    r"|(?:creo|pienso|supongo) que es mejor|(?:es|seria) mejor|i think it's better"
    r"|un momento|un segundo|en realidad|de hecho|deja|dejalo|sorry|actually|or rather"
    r"|rather|better"
    r"|wait|hold on|no wait|instead|je veux dire|plutot|pardon|entschuldigung|ich meine|lieber|sino)"
)
_FIX_BEFORE = _ends(_FIX)
_WRONG_WORD = re.compile(SAID_WRONG)
#: A change of mind about something the line does not name: "ay, no, un té", "ay, no, perdona, un té".
_AY_NO = re.compile(
    r"(?:^|[.!…]) (?:(?:ay|uy|huy|uf|oh|ah|espera|perdon|perdona|wait|sorry) (?:, )?)+no (?:, )?(?:(?:perdona|perdon|perdone|lo siento|sorry) (?:, )?)*$"
)
_NOT_MINE = _ends(
    r"(?:(?:esto|eso|este|esta|ese|esa) )?no es lo (?:que|mio)(?: (?:he pedido|pedi|habia pedido|queria|pedimos))?"
)
_ALSO_BEFORE = _ends(r"(?:tambien|ademas|also|too|as well|aussi|auch|plus)")
_AND_BEFORE = _ends(r"(?:y|e|and|et|und|&|\+)")
_OR_BEFORE = _ends(r"(?:o|u|or|ou|oder)")
_WITH_BEFORE = _ends(r"(?:con|with|avec|mit)")
#: Where a new clause starts, whatever stood before it.
_NEW_CLAUSE = re.compile(
    r"(?<![a-z0-9'])(?:[;:….!?¿¡()—–]|pero|sino|but|mais|aber|sondern|nada mas|nothing else|asi que|por eso) $"
)
#: Something the menu has more than one of, or none, before the "and": "dos cafés y una tostada".
_COUNTED_THING = re.compile(
    rf"(?:^|[,.!?¿¡…:]) (?:{_ASIDE} (?:, )?)?{_NUM} [a-z']+(?: (?:de|con|of|with) [a-z']+)? $"
)
#: The same for what there is only one of: "la cuenta y un té para llevar", "the menu and a coffee".
_BILL_OR_MENU = re.compile(
    rf"(?:^|[,.!?¿¡…:]) (?:{_ASIDE} (?:, )?)?(?:la|el|mi|nuestra|the|my|our|l'|die)(?: |(?<='))"
    r"(?:cuenta|carta|nota|factura|ticket|recibo|menu|bill|check|receipt|addition|carte|rechnung|karte) $"
)
#: "Al final, tres": what there is to be, whatever was said before.
_IN_THE_END = re.compile(r"(?<![a-z'])(?:al final|finalmente|in the end|finally)(?![a-z'])")
_COMMA = re.compile(r", $")
_REFERS = _ends(
    r"(?:a|de|en|con|por|para|que|como|entre|sobre|desde|hasta|segun|contra|hacia|cual|donde"
    r"|to|of|in|with|for|on|about|from|like|than|at|between|dans|avec|pour|chez|zu|von|mit|fur|auf|als)"
)
_LINK_BEFORE = _ends(_INFINITIVE)

#: One for somebody else is one more, whatever is on the bill: "un café con
#: leche para mi amiga". "Para mí" is not: that may be the one ordered.
_SOMEONE = (
    rf"(?:para (?:{PEOPLE}|ella|ellos|ellas)|for (?:{PEOPLE}|him|her|them)"
    r"|pour (?:mon|ma) (?:ami|amie|femme|mari|fils|fille))"
)
#: "Mi novio también quiere un cortado."
_THEY_WANT = re.compile(rf"(?<![a-z'])(?:{PEOPLE}|ella|el|ellos|ellas|he|she|they)(?: (?:tambien|also))? $")
#: "Para mi marido, lo mismo: ..."
_THEIRS_OPENS = re.compile(rf"(?:^|[.!…]) (?:y )?{_SOMEONE}(?: ,)?(?: (?:lo mismo|igual|tambien|the same|also))?(?: ,)? $")
#: "Para él la tostada": the article that follows has been read.
_SOMEONE_BEFORE = _ends(rf"(?:{_SOMEONE}|para el)")
#: "Yo quiero un café solo y mi amiga un té": the verb is not said again.
#: ("El" may be "él"; before "otro" it never is.)
_THEY_TOO = re.compile(
    rf"(?:^|(?<=[,.!…])|(?<= y)|(?<= e)|(?<= and)) (?P<who>(?:{PEOPLE}|el|ella|ellos|ellas|(?:her|him|them)self)(?: (?:tambien|also))?) $"
)

#: Where some of them go: "uno para llevar".
_FOR_WHERE = r"(?:para (?:llevar|aqui|(?:tomar|comer)(?: aqui)?|mi|nosotros|nosotras)|to go|for (?:here|me|us)|take away)"

_FOR_WHOM = rf"(?:{_SOMEONE}|{_FOR_WHERE}|para (?:el|ti|usted|vosotr[oa]s))"
_ONE_OR_MORE = rf"(?:{_NUM}|otr[oa]|another)"
#: "Para ella otro": the same as "otro para ella".
_WHOM_FIRST = re.compile(
    rf" (?P<whom>{_FOR_WHOM}) (?P<n>{_ONE_OR_MORE})(?= (?:[,.!?…]|y |and |por favor|please|gracias|thanks|tambien|too)| $)"
)
#: "Uno para mí", "uno y otro para llevar": what one of them gets, or two.
_SHARE = rf"(?:{_NUM} (?:y|and) (?=otr[oa]|another))?{_ONE_OR_MORE} {_FOR_WHOM}(?![a-z0-9'])"
_SHARES = rf"(?P<shares>{_SHARE}(?:(?: ,)?(?: (?:y|e|and))? {_SHARE})*)(?= (?:[,.!?…]|y |and |por favor|please|gracias|thanks|tambien)| $)"
_SO_MANY_OF = rf"(?P<total>{_NUM})(?P<of>(?: (?!(?:{_NUM}|para|for|to) )[a-z']+){{0,4}})"
#: "Dos tés para nosotros, uno..." are those two; "un té para mí, uno..." is one of several.
_FOR_ONE = rf"(?:para (?:{ONE_PERSON}|mi|ti|usted|ella|el)|for (?:{ONE_PERSON}|me|him|her))"
_FOR_ALL = r"(?:para (?:llevar|aqui|(?:tomar|comer)(?: aqui)?|nosotr[oa]s|ellos|ellas)|to go|for (?:here|us|them)|take away)"
_SHARED_OUT: Tuple[re.Pattern[str], ...] = (
    re.compile(rf" {_SO_MANY_OF}(?P<all> {_FOR_ALL})? [,:] {_SHARES}"),  # "dos cruasanes, uno para mí y otro para ella"
    re.compile(rf" {_SO_MANY_OF}(?P<first> {_FOR_ONE})(?: ,)? {_SHARES}"),  # "un té para mí, uno para ella y otro para él"
    re.compile(rf" {_SHARES}"),  # "uno para mí y otro para ella"
)
_IN_A_SHARE = re.compile(rf"(?<= )(?:(?P<n>{_NUM})|otr[oa]|another)(?= )")

# What can follow the name.
_NOT_ITS_OWN = rf"(?!(?:{_NUM}|el|la|los|las|the|mi|mis|otr[oa]s?|por|para|que) )"
_HOW_IT_IS = re.compile(
    r"^ (?:(?:, )?(?:con|sin|with|without|avec|sans|mit|ohne) (?:(?:un poco de|poc[oa]|much[oa]|mas|extra|a bit of"
    rf"|la|el) )?{_NOT_ITS_OWN}[a-z']+(?: de [a-z']+)?"
    rf"|(?:, )?(?:no )?(?:muy|bien|poco|un poco|mas|menos|bastante|very|extra) {_NOT_ITS_OWN}[a-z']+"
    r"|(?:, )?(?:de (?:la casa|siempre|hoy|aqui|la abuela|desayuno|postre|merienda|almuerzo)|del dia|para (?:el )?(?:desayun[oa]r?|merendar|almorzar|cenar))"
    r"|(?:, )?(?:calientes?|fri[oa]s?|templad[oa]s?|natural(?:es)?|fresc[oa]s?|descafeinad[oa]s?|dobles?|cort[oa]s?"
    r"|larg[oa]s?|tostad[oa]s?|enter[oa]s?|pequen[oa]s?|grandes?|median[oa]s?|normal(?:es)?|verdes?|negr[oa]s?"
    r"|hot|cold|iced|large|small|big|medium|decaf|warm|fresh|to go|para llevar|para tomar aqui|para aqui|aqui))"
    r"(?![a-z0-9'])"
)
_FOR_ME_AFTER = _starts(r"(?:, )?(?:para mi|para nosotros|for me|for us|pour moi|fur mich)")
_MORE_AFTER = _starts(r"(?:mas|more|de mas|extra|adicional(?:es)?|en plus|dazu)")
_SOMEONE_AFTER = _starts(rf"(?:, )?(?:(?:tambien|too|also) (?:, )?)?{_SOMEONE}")
_ALSO_AFTER = _starts(r"(?:, )?(?:tambien|too|also|as well|aussi|auch)")
#: "Mejor un té", "prefiero un té", "un té, mejor": in place of something, most likely.
_RATHER = re.compile(
    r"(?<![a-z'])(?:que sean?|mejor|prefier[eo]|preferimos|preferiria|prefeririamos|prefer|rather|instead|actually|en realidad"
    r"|(?:he )?cambi(?:ado|e) de (?:idea|opinion)|pensandolo (?:bien|mejor)|en su lugar|on second thoughts?"
    r"|i(?:'ve| have)? changed my mind|bueno (?:, )?no ,)(?![a-z'])"
)
_RATHER_AFTER = _starts(rf"(?:, )?(?:mejor|instead|rather|en su lugar)(?= (?:[,.!…]|{_PLEASE}|{_THANKS})| $)")
#: "Un cruasán solo.": one, and no more. A tea "solo" has no milk in it.
_ONLY_AFTER = _starts(rf"(?:, )?(?:solo|solamente|only)(?= (?:[,.!…]|{_PLEASE}|{_THANKS})| $)")
_COUNT_AFTER = _starts(rf"(?:, )?(?P<n>{_NUM})(?= (?:[,.!]|{_PLEASE}|{_THANKS})| $)")
#: "Quítalo", "scratch that": a cancel whose object is a pronoun.
_CANCEL_STEM = r"(?:cancel|anul|quit|borr|retir|elimin)"
_CANCEL_IT = (
    rf"(?:{_CANCEL_STEM}(?:a|e|ar)(?:me|nos)?l[oa]s?"
    r"|(?:cancel|scratch|forget|remove|take off|take back) (?:that|it|this|them|those|the last one))"
)
_CANCEL_VERB = rf"{_CANCEL_STEM}(?:a|as|e|ar|o|amos)(?:me|nos)?"
_CANCEL_THAT = (
    rf"(?:{_CANCEL_IT}|{_CANCEL_VERB} (?:eso|esto|aquello|es[ea]|es[oa]s|lo ultimo|lo de antes)"
    r"|ya no (?:me )?l[oa]s? (?:quiero|queremos|necesito|necesitamos|pongas?)"
    r"|olvid(?:a|e)(?:te de|se de)? eso|olvidal[oa]|never mind|nevermind)"
)
_DROPPED_AFTER = _starts(
    rf"(?:, |— )?(?:(?:mejor|please|por favor|actually) )?(?:(?P<that>{_CANCEL_IT})"
    r"|ya no (?:me )?l[oa]s? (?:quiero|queremos|necesito|pongas)|ya no (?:me )?(?:apetecen?|quiero)"
    r"|(?:ya )?no (?:me |nos )?hacen? falta|l[oa]s? (?:dejo|dejamos|dejare|dejaremos) para [a-z]+|off(?= (?:[,.?!]|the|my|please)))"
)
#: What a no said after the name can be followed by, and still be a no to it.
_AFTER_NO = (
    r"(?= (?:[,.!;…]|(?:mejor|sino|better|wait|espera|gracias|thanks|pero|but|y|ni|plutot|lieber|doch"
    rf"|{_PLEASE})(?![a-z']))| $)"
)
_REFUSED_AFTER = re.compile(
    r"^ (?P<pause>, |… )?(?:(?:ay|uy|huy|uf|oh|ah|eh|bueno|espera|perdon) (?:, )?)*"
    r"(?:(?:mejor|pues|ya|al final|creo que|actually|maybe|better|ahora|hoy) )*"
    rf"(?:(?:no|nope|non|nein|tampoco|either){_AFTER_NO}"
    r"|(?:ya )?no (?:me |nos )?l[oa]s? (?:quiero|queremos|quiere|quieren|necesito|pongas?|traigas?|des|sirvas"
    r"|voy a (?:querer|tomar)|he pedido|pedi)(?P<ends>.*)"
    rf"|(?:no|nunca) (?:quiero|queremos){_AFTER_NO}"
    r"|que (?:yo |nosotros )?no (?:(?:he|hemos|habia) (?:tomado|pedido|comido|bebido|probado)|pedi|pedimos|tome)"
    rf"|(?:i |we )?(?:don't|dont|do not) want (?:it|that|them|those){_AFTER_NO})"
)
#: What may follow "no lo quiero", and still be a no to it.
_NOTHING_ELSE = re.compile(
    rf"^(?: (?:{_PLEASE}|{_THANKS}|ya|tampoco|either|anymore|al final|perdon|sorry|ahora|hoy|lo siento))*"
    r"(?= (?:[,.!;:…—]|(?:pero|sino|porque|que|but|because|y|ni|o|and|or|nor|mejor)(?![a-z']))| $)"
)
_FINE_AFTER = _starts(
    r"(?:no )?(?:esta|estaria|va|me va|suena|seria|me vale|is|would be|sounds) (?:bien|genial|perfecto"
    r"|estupendo|mal|fine|good|great|perfect|nice|lovely)"
)
_TASTE_AFTER = _starts(r"(?:que )?(?:(?:si|no) )?(?:tambien )?(?:me|nos) (?:gustan?|encantan?)")
_IS_AFTER = _starts(
    r"(?:(?:que )?(?:no )?(?:es|son|era|esta|estan|estaba|cuestan?|lleva|llevan|tiene|tienen|hay|suena|parece|seria"
    r"|sabe|huele|viene|incluye|me (?:gustan?|encantan?|parece|basta)|nos (?:gusta|encanta)|contiene"
    r"|is|are|was|were|isn't|has|have|costs?|looks?|sounds?|comes?|tastes?)"
    r"|vale(?: solo)? \d[\d.,]*€?|(?:a |por )?\d+[.,]?\d* ?(?:€|euros?|centimos|eur)|(?:a |por )?\d+[.,]\d+)"
)
#: How it is somewhere else, or as a habit: "un café en Londres cuesta cinco libras", "dos cafés al día es mucho".
_ELSEWHERE_AFTER = _starts(
    r"(?:en (?!vaso|taza|copa|barra|mesa|terraza)[a-z]+(?: [a-z]+){0,2}|al (?:dia|mes)|a la semana|por (?:dia|semana|la manana|la tarde)|in [a-z]+(?: [a-z]+)?|a day|per day)"
    r" (?:no )?(?:es|son|era|eran|seria|cuestan?|costaba|valen?(?! [,.!])|salen?|estan?(?! bien)|saben?|tienen?|me gustan?|is|are|was|costs?|tastes?)"
)
_ASKED_AFTER = _starts(
    r"(?:(?:, )?(?:¿ )?(?:y )?(?:eso|esto|es[ea]|est[ea]) que (?:es|son|lleva|llevan|tiene|tienen)|(?:, )?(?:¿ )?(?:cuanto (?:cuestan?|costarian?|valen?|valdrian?|salen?|saldrian?)|a cuanto (?:esta|estan)|que (?:es|son|lleva|llevan|tiene"
    r"|precio)|how much (?:is|are|does|do)|what's|what is)|cuanto|cual|como es|donde|how much)"
)
_ORDERED_BEFORE = _starts(r"que (?:ya )?(?:te |le |os )?(?:pedi|he pedido|pedimos|hemos pedido|tengo|tenia)")
_YES_AFTER = _starts(
    r"(?:, )?(?:si|yes)(?: (?:que )?(?:me )?l[oa]s? (?:quiero|queremos|pones?|dejas?))?"
    r"(?= (?:[,.!;…]|(?:y|pero|gracias|por favor)(?![a-z']))| $)"
)
_LESS_AFTER = _starts(r"(?:menos|less|fewer|de menos)(?= (?:[,.!]|(?:por favor|please|gracias)(?![a-z']))| $)")
#: "Un cruasán, no dos."
_NOT_SO_MANY = re.compile(rf"^ (?:, (?:y )?|y |and )(?:no|not) (?P<n>{_NUM})(?= (?:[,.!…]|{_PLEASE})| $)")
#: "Un café con leche para cada uno": as many as there are people. "Para todos" may be one to share.
_EACH_AFTER = _starts(
    r"(?:, )?(?:para (?:cada un[oa]|cada persona|(?P<all>tod[oa]s))|cada un[oa]|each"
    r"|for (?:each of us|(?P<all_of_us>everyone|all of us)))"
)
_HOW_MANY_OF_US = re.compile(rf"(?<![a-z'])(?:somos|seremos|we are|we're|there are) (?P<n>{_NUM})(?![a-z0-9'])")
#: Said of the list as a whole: "un cortado y un café con leche no son lo mismo".
_THEY_ARE = _starts(
    r"(?:, )?(?:no )?(?:(?:son|eran|are|aren't) (?!para |for |to go |todo |that's |" + _NUM + r" (?!euros? |€))[a-z0-9']+"
    r"|cuestan|valen"
    r"|llevan|tienen|estan|parecen|saben|vienen|(?:me|nos|te) (?:gustan|encantan|parecen)|cost|look|taste|come)"
)
#: What a whole list costs: "un zumo y una tostada cuánto cuestan".
_THEY_COST = _starts(
    r"(?:, )?(?:¿ )?(?:cuanto (?:cuestan|costarian|valen|valdrian|salen|saldrian)|a cuanto (?:estan|salen)|how much (?:are|do))|cuanto (?:es|son|seria|serian)"
)
#: The same with a verb for one: "un café y un cruasán, ¿cuánto cuesta?", and not "¿cuánto cuesta el cruasán?".
_IT_COSTS = _starts(
    r"(?:, )?(?:¿ )?(?:cuanto (?:cuesta|vale|sale|costaria|valdria|saldria)|a cuanto (?:esta|sale)|que precio (?:tienen?|son)|how much (?:is|does|would))"
    r"(?! (?:el|la|los|las|un|una|the|an?) )"
)
_COSTS_AFTER = _starts(
    r"(?:(?:, )?(?:¿ )?(?:y )?(?:cuanto (?:cuestan?|costarian?|valen?|valdrian?|salen?|saldrian?)|a cuanto (?:esta|estan)|que precio|how much (?:is|are|does|do|would)))"
)
#: "I'd love the cake, but I'm stuffed."
_BUT_NOT = re.compile(
    r"^ (?:[a-z' ]+ )?(?:, )?(?:pero|but|mais|aber) (?:[a-z]+ )?(?:no (?:puedo|podemos|debo|deberia|tengo)|estoy|soy|es (?:muy"
    r"|demasiado)|i'm|i (?:can't|shouldn't|am|really)|it's too)(?![a-z'])"
)
#: The same of one that is asked for by number: "quiero una tarta, pero estoy a dieta". "...pero no tengo efectivo" still orders it.
_BUT_NEVER = re.compile(
    r"^ (?:[a-z' ]+ )?(?:, )?(?:pero|but|mais|aber) (?:(?:hoy|ahora|creo que|la verdad|es que|today|now) )*(?:"
    r"no (?:puedo|podemos|debo|deberia)(?! (?:pagar|esperar|quedarme|hablar|decir))|(?:ya )?no tengo (?:dinero|hambre|sed)|estoy (?:a dieta|llen[oa])"
    r"|soy (?:alergic|celiac|diabetic|intolerante|vegan)[a-z]*|(?:es|son|esta|estan|(?:me )?parecen?) (?:muy|demasiado|un poco|bastante) (?:car[oa]s?|grandes?|dulces?|pesad[oa]s?)"
    r"|(?:veo que )?(?:ya )?no (?:quedan?|hay|tienen?|teneis|venden)|(?:ya )?no (?:me|nos) da tiempo|engordan?"
    r"|tengo que (?:cuidarme|adelgazar)|me sientan? mal"
    r"|i'm (?:on a diet|full|stuffed|allergic|diabetic|not hungry)|i (?:can't|cannot|shouldn't|have no money|don't have (?:any |the )?money)(?! (?:pay|wait|stay|speak|say))"
    r"|(?:it's|that's|they're) too (?:expensive|big|sweet|much)|(?:i see )?there (?:are|is) (?:none|no more))(?![a-z'])"
)
#: "En vez de dos cruasanes, uno."
_INSTEAD_SO_MANY = re.compile(
    rf"^ (?:, )?(?:(?:mejor|solo|ponme|pongame|dame|quiero|just|only|make it) )*(?P<n>{_NUM})(?= (?:[,.!]|{_PLEASE})| $)"
)
#: Another number, right after: "tres cafés, no, cuatro", "un zumo no, dos".
_SET_AFTER = re.compile(
    rf"^ (?:(?:, |… )(?:no|perdon|digo) (?:, )?(?:mejor )?|no , )(?:que sean? )?{_NUM}(?: (?:[,.!…]|{_PLEASE}|{_FOR_WHERE}))* $"
)
#: The same before another item: "tres cortados, no, dos, y un zumo".
_RECOUNTED_AFTER = re.compile(
    rf"^ (?:, |… )?(?:(?:{_FIX}|no) (?:, )?){{1,10}}(?:que sean? )?(?P<n>{_NUM})(?= (?:, )?(?:y|e|and|et|und) )"
)

# What a sentence, or the rest of one, says without naming an item.


def _word_of(pattern: str) -> re.Pattern[str]:
    """One word or phrase of ``pattern``, with the space before it.

    A text made of such words is read one at a time (``_through``), never by
    a pattern that repeats them: where a phrase is also two words, that would
    try every way to cut the text up.
    """
    return re.compile(rf" (?:{pattern})(?= )")


def _through(words: re.Pattern[str], text: str) -> int:
    """Where the words ``text`` opens with end."""
    at = 0
    while True:
        found = words.match(text, at)
        if found is None:
            return at
        at = found.end()


#: What such a sentence can open with.
_OPENS = _word_of(
    rf"(?!{_SOMEONE} )(?:{_FIX}|{_PLEASE}|{_THANKS}|{_ASIDE}|no|si|yes|o|y|e|and|pero|but|so|asi que|por eso|solo|solamente|only|just"
    r"|tambien|ademas|also|para mi|for me|si (?:hay|tienen|tienes|quedan?)|[,.…;:!¡¿])"
)
_OF_THOSE = r"(?: (?:de (?:es[oa]s|est[oa]s|ell[oa]s|l[oa]s mism[oa]s|lo mismo|l[oa]s dos)|of (?:those|them|the same)))?"
_ENDS = (
    rf"(?: (?:{_PLEASE}|{_THANKS}|mejor|tambien|igual|entonces|solo|nada mas|no mas|ya|too|also|then|instead|para llevar"
    r"|perdon|perdona|perdone|lo siento|sorry"
    r"|para tomar aqui|to go|para mi|for me|y (?:ya esta|ya|listo|nada mas|me voy|nos vamos|eso es todo)|[,.!…]))*"
)
_CLOSED = rf"{_ENDS} $"
#: The same for a request, which may be put as a question.
_CLOSED_ASKED = rf"{_ENDS}(?: \?)?{_ENDS} $"
_ASK_FOR = rf"(?:(?:{_ASKING}|{_ASKING_FOR_THEM})(?: {_INFINITIVE})?)"
#: What says how many there are: "son dos", "solo pedí uno".
_BE = (
    r"(?:que sean?|son|eran?|serian|es|(?:yo )?(?:solo )?(?:pedi|pedimos|he pedido|hemos pedido|dije|he dicho|queria)"
    r"|make (?:it|that|them)|it's|it was|i (?:only )?(?:ordered|said|asked for))"
)
#: "Me lo llevo", "ponmela", "¿me la puedes poner?", and the same of several: "me los llevo".
_THAT_ONE = (
    r"(?:me l[oa]s? (?:llevo|pones?|das?|traes?|quedo|tomo|como|pido|(?:puedes?|podrias?) (?:poner|dar|traer|servir))"
    r"|(?:pon|ponga|da|de|trae|traiga|sirve|sirva)(?:me|nos)l[oa]s?|l[oa]s? (?:quiero|tomo|quisiera|querria|pido|pruebo"
    r"|probare|tomare|(?:voy|vamos) a (?:probar|tomar|pedir))|(?:quiero|quisiera|voy a|me gustaria|puedo)"
    r" (?:probar|tomar|pedir)l[oa]s?|i'll (?:take|have|try) (?:it|that|them|those)|i'd like (?:it|that|them|those)"
    r"|can i (?:have|get|try) (?:it|that|them|those))"
)
_SAME = r"(?:lo mismo|igual|(?:the )?same)"
#: What a thing is had with, and no counter sells by itself.
GOES_WITH = (
    r"(?:azucar|sacarina|miel|limon|leche(?: (?:fria|caliente|de [a-z]+))?|hielo|canela|nata|espuma|aceite|tomate"
    r"|mantequilla|mermelada|jamon|queso|sal|gas|sugar|milk|honey|lemon|ice|cinnamon|cream|oil|tomato|butter|jam|ham|cheese)"
)
_HAD_WITH = rf"(?: (?:con|sin|with|without) {GOES_WITH})?"
#: "Con uno basta", "one is enough": that many, and no more.
_WILL_DO = (
    r"(?:(?:me |nos )?(?:basta|bastan|vale|valen|sirve|llega|alcanza)|(?:me |nos )?(?:esta|estaria|va|viene) (?:bien|perfecto|genial)"
    r"|(?:es|son|seria) (?:suficientes?|bastantes?)|(?:ya )?(?:tengo|tenemos|voy|vamos) (?:suficiente|bastante|de sobra|bien|servid[oa]s?)"
    r"|(?:is|are) (?:enough|fine|plenty|good|ok|okay|perfect)|will do)"
)
#: Read after what the text opens with, in this order.
_LOOSE: Tuple[Tuple[str, re.Pattern[str]], ...] = tuple(
    (does, re.compile(f"^ {pattern}"))
    for does, pattern in (
        (LESS, rf"(?:(?:me|nos) )?(?:{_CANCEL_VERB}|sobra) (?P<n>{_NUM}){_OF_THOSE}{_CLOSED_ASKED}"),
        (LESS, rf"(?:(?:me|nos) )?(?:{_CANCEL_VERB}|sobra) (?:la|el) otr[oa]{_CLOSED_ASKED}"),
        (LESS, rf"(?P<n>{_NUM}) menos{_CLOSED}"),
        (MORE, rf"(?:{_ASK_FOR} )?(?:otr[oa](?: igual| mas| {CONTAINER})?|otr[oa]s (?P<n>{_NUM})|(?P<n2>{_NUM}) (?:mas|more)"
               rf"|another(?: one)?|one more){_OF_THOSE}{_HAD_WITH}(?: (?:{_SOMEONE}|para mi|for me|para [a-z]+))?{_HAD_WITH}"
               rf"{_CLOSED_ASKED}"),
        (MORE, rf"(?:{_SOMEONE}) (?:, )?(?:otr[oa](?: igual)?|(?P<same>{_SAME})){_CLOSED}"),
        (MORE, rf"(?P<same>{_SAME}) {_SOMEONE}{_CLOSED_ASKED}"),
        (MORE, rf"(?P<same>(?P<too>{_SOMEONE} (?:tambien|too|also|as well))){_CLOSED}"),
        (MORE, rf"(?:{_ASK_FOR} )?(?P<same>(?:lo mismo|(?:the )?same|igual)(?: ,)? (?P<again>otra vez|de nuevo|again|once more)"
               rf"|(?:otra vez|de nuevo)(?: ,)? lo mismo|(?:otra|another) (?:ronda|round)){_CLOSED_ASKED}"),
        (MORE, rf"(?:{_ASK_FOR} )?(?P<bare>lo mismo|the same|same){_CLOSED_ASKED}"),
        (SET, rf"(?P<enough>)(?:(?:con|with) )?(?P<n>{_NUM})(?: {_WILL_DO}|'s (?:enough|fine|plenty|good)){_CLOSED}"),
        (SET, rf"(?P<enough>)(?:(?:me |nos )?(?:basta|vale|sirve|llega)|(?:ya )?(?:tengo|tenemos) (?:suficiente|bastante|de sobra)) con"
              rf" (?P<n>{_NUM}){_CLOSED}"),
        (SET, rf"(?P<be>{_BE} )?(?P<n>{_NUM})(?: (?:, )?(?:y )?(?:no|not) (?P<was>{_NUM})){_CLOSED}"),
        (SET, rf"(?P<be>{_BE} )?(?P<not>{_NUM}) (?:, )?(?:sino|son|eran|es|it's|but|,) (?:sino )?(?P<n>{_NUM}){_CLOSED}"),
        (SET, rf"(?P<be>{_BE} )?(?P<n>{_NUM})(?: (?:solo|no mas|nada mas|solamente))?{_CLOSED}"),
        (TAKE, rf"(?P<asks>{_ASK_FOR}) (?P<n>{_NUM})(?: {CONTAINER})?{_OF_THOSE}(?: (?P<whose>{_SOMEONE}|{_FOR_WHERE}))?{_CLOSED_ASKED}"),
        (TAKE, rf"(?P<n>{_NUM})(?: {CONTAINER})?{_OF_THOSE}(?: (?P<whose>{_SOMEONE}|{_FOR_WHERE}))?{_CLOSED}"),
        (TAKE, rf"(?P<asks>{_THAT_ONE}){_CLOSED_ASKED}"),
    )
)
#: "Un par, por favor.", "media docena": words that are as good as a number where no name follows them.
_LIKE_A_NUMBER = (
    (re.compile(r" (?:media docena|half a dozen|une demi douzaine|ein halbes dutzend)(?= )"), " 6"),
    (re.compile(r" (?:(?:una|a|one|une|ein) )?(?:docena|dozen|douzaine|dutzend)(?= )"), " 12"),
    (re.compile(r" (?:un par|a couple|a pair)(?= )"), " 2"),
)
#: "Cien, por favor.": the character has to ask.
_BIG_ONLY = re.compile(rf"^ (?:{_ASK_FOR} )?{_BIG}(?! gracias){_OF_THOSE}{_CLOSED_ASKED}")
#: "Cancélalo todo", "quita todo": wherever a sentence says it.
_CLEARS = re.compile(
    rf"(?<![a-z'])(?:(?:{_CANCEL_VERB}|{_CANCEL_IT}) todo(?! (?:menos|excepto|salvo|lo|el (?!pedido)|la|los|las) )"
    rf"|{_CANCEL_VERB} (?:el|mi) pedido|cancel (?:everything|it all|(?:the|my) (?:whole )?order))(?![a-z'])"
)
#: "Quítame lo demás": all but what the sentence names.
_CLEARS_REST = re.compile(
    rf"(?<![a-z'])(?:{_CANCEL_VERB} (?:todo )?(?:lo demas|el resto|l[oa]s demas|lo otro)"
    r"|(?:cancel|remove|scratch|take off) (?:the rest|the others|everything else|all the rest))(?![a-z'])"
)
_TAKES_BACK = re.compile(rf"(?<![a-z']){_CANCEL_THAT}(?![a-z'])")
_WAITS = re.compile(
    r"^ (?:(?:ay|uy|oh|eh|perdon|perdona|pues|bueno) |[,…] )*"
    r"(?:no (?:, )?(?:espera|espere|un momento|un segundo|wait|hold on|dejal[oa])|mejor (?:no|nada))"
    r"(?: (?:[,.!…]|mejor no|mejor nada|nada|no))* $"
)
_WHAT_IS_IT = re.compile(
    r"^ (?:[¿…,] |(?:y|pero|eh|perdon|perdona|and|sorry) )*(?:(?:(?:eso|esto) )?que (?:es|son|significa|lleva|quiere decir)"
    r"(?: (?:eso|esto))?|what's (?:that|it|this)|what is (?:that|it|this))(?: exactamente| exactly)? \? $"
)
#: A cancel that does not open what it is said in.
_LESS_LATER = re.compile(rf"^.* [,.;:…—](?= (?:(?:me|nos) )?{_CANCEL_VERB} (?:{_NUM}|(?:la|el) otr[oa]) )")
_ONE_THING = re.compile(rf"(?:{_CANCEL_STEM}(?:a|e|ar)(?:me|nos)?l[oa]|(?:it|the last one)|olvidal[oa]|never ?mind)$")
#: "¿En lugar del café, o además?" "En su lugar." "Los dos."
_IN_ITS_PLACE = re.compile(
    rf"^ (?:(?:si|yes|no(?= ,)|pues|mejor|{_PLEASE}|,) )*(?:en su lugar"
    r"|en (?:vez|lugar)(?: del otro| de (?:eso|ese|esa|(?:el|la|lo) otr[oa]|algo(?: que (?:ya )?(?:he|habia) pedido)?))?|en cambio"
    rf"|instead(?: of (?:it|that|the other(?: one)?))?|in (?:its|their) place|(?:me )?cambi(?:a|e|as|ar)(?:me|nos)?l[oa]|l[oa] cambias|(?:swap|change) (?:it|them)){_CLOSED}"
)
#: (A no in front of it has a comma: "no, los dos" is not "no quiero los dos".)
_AS_WELL = re.compile(
    rf"^ (?:(?:si|yes|no(?= ,)|pues|vale|claro|venga|bueno|perfecto|genial|exacto|eso es|asi es|ok|okay|entonces|quiero|queremos|me (?:llevo|quedo(?: con)?|pones?|das?)|(?:pon|ponga|da|de|trae|traiga)(?:me|nos)"
    rf"|i'll (?:take|have)|{_PLEASE}|,) )*(?:ademas|tambien|aparte|as well|too|also|in addition"
    rf"|(?P<both>l[oa]s dos(?: cosas)?|amb[oa]s(?: cosas)?|un[oa] de cada(?: un[oa]| cosa)?|both(?: of them)?|one (?:of )?each"
    rf")){_CLOSED}"
)
_FIXES = re.compile(rf"(?<![a-z']){_FIX}(?![a-z'])")
#: What makes a number put right the one before it.
_CORRECTS = re.compile(rf"(?<![a-z'])(?:(?:{_FIX}|bueno|solo|solamente|only|just|pero)(?![a-z'])|no ,)")
_REFUSING = re.compile(r" (?:no|ni|nunca|tampoco|not|never|sin|without)$")
_YES_NOT = re.compile(r"(?<![a-z'])(?:si|yes|yeah|vale|claro|ok|okay)(?: ,)? no$")
_SAID_NO = re.compile(r"(?<![a-z'])(?:no|nope|nah|non|nein)(?![a-z'])")
_SAID_YES = re.compile(
    r"(?<![a-z'])(?:si|yes|yeah|yep|sure|claro|por supuesto|vale|venga|ok|okay|okey|de acuerdo|bueno|oui|ja)(?![a-z'])"
)
_SAID_ONLY = re.compile(r"(?<![a-z'])(?:solo|solamente|unicamente|only|just|nada mas|no mas)(?![a-z'])")
#: "Para mí solo el té": the rest is for somebody else.
_FOR_ONE_OF_US = re.compile(rf"(?<![a-z'])(?:{_FOR_WHOM}|yo|a mi|{PEOPLE}|for (?:me|him|her|them))(?![a-z'])")
#: Said of some of them, and not of how many there are to be: "solo uno para llevar".
_SOME_OF_THEM = re.compile(rf"(?<![a-z'])(?:{_SOMEONE}|{_FOR_WHERE})(?![a-z'])")
#: "Sí, pero el zumo no.", "vale, sin el zumo"
_YES_BUT = re.compile(
    r"^ (?:(?:pues|bueno|ay|ah|,) )*(?:si|yes|vale|claro|ok|okay)(?: ,)? (?:pero|but|sin|menos|excepto|salvo|without|except)(?= )"
)
#: "Sí, pero con un café solo", "vale, pero también un té": more, and the yes holds.
_YES_BUT_WITH = re.compile(
    r"^ (?:(?:pues|bueno|ay|ah|,) )*(?:si|yes|vale|claro|ok|okay)(?: ,)? (?:pero|but) (?:(?:quiero|ponme|dame|i want|i'd like) )?"
    r"(?:con|with|tambien|also|ademas|primero|first|antes|luego|despues)(?= )"
)
#: "El café, sí, pero solo."
_YES_BETWEEN = re.compile(r"(?<=[a-z0-9]) ,? ?(?:si|yes)(?: ,)? (?=(?:pero|but) )")
#: "Sí, y otro para ella."
_YES_AND = re.compile(r" (?:si|yes|vale|claro|venga|ok)(?: ,)? (?:y|and)$")

#: What was just named, pointed at: "ponme esa", "me quedo con ese".
_POINTS = r"(?:es[aeo]s?(?: mism[oa]s?)?|(?:that|this) one|that|those)"
#: A yes: to "¿te pongo un cruasán?", or after a no ("el zumo no... bueno, sí").
_FIRM_YES = (
    r"(?:si que l[oa] quiero|claro que si|si insist(?:es|e)|si quiero|si|claro|por supuesto|desde luego|como no|dale|yes"
    r"|es[eo] es|eso mismo|exacto|exactamente|correcto|asi es|that's (?:right|correct)|exactly|correct"
    r"|yeah|yep|sure|of course|absolutely|definitely|oui|bien sur|ja"
    rf"|gerne|{_PLEASE}|l[oa] quiero|me apetece|me encantaria|me gustaria|me has convencido|no puedo decir que no"
    r"|i'd love (?:one|that|it|some|to)|go ahead|why not|(?:that |it )?sounds (?:good|great|lovely|perfect|delicious|nice)"
    r"|suena (?:muy )?bien|buena idea|me parece (?:muy )?bien|adelante"
    rf"|(?:me pones?|ponme|dame|deme|quiero|quisiera|traeme|tomare|i'll (?:have|take)) (?:un[oa]|one|it|l[oa]|{_POINTS})|ponl[oa]"
    rf"|ponmel[oa]|me (?:quedo|llevo) (?:con )?{_POINTS}|es[ae]s?(?: mism[oa]s?)?|es[ao]s? mism[oa]s?|(?:that|this) one)"
)
_WEAK_YES = r"(?:vale|ok|okay|okey|bueno|perfecto|genial|estupendo|venga|de acuerdo|eso|esta bien|great|perfect|alright)"
_YES_WORD = _word_of(
    rf"(?P<firm>{_FIRM_YES})|(?P<weak>{_WEAK_YES})|(?P<n>{_NUM})(?: (?:o|or|a|to) (?P<or>{_NUM}))?"
    rf"|{_THANKS}|{_ASIDE}|que rico|que bien|que bueno|tambien|mejor|entonces|too|also|otr[oa]|mas|more|another|one|y|and"
    r"|pero|but|de esos|de esas|para mi|(?:oh |how |very )?(?:nice|lovely|cool|wonderful|excellent)|[,.!…¡]"
)
#: A yes that is said when something else is asked for besides: "vale, y un zumo", "claro, y la cuenta".
_ACCEPTS = r"(?:vale|claro(?: que si)?|venga|ok|okay|okey|de acuerdo|por supuesto|yes|yeah|yep|sure|of course)"
_ACCEPTS_WARMLY = r"(?:perfecto|genial|estupendo|great|perfect)"
_ACCEPTS_AND = _ends(rf"(?:{_ACCEPTS}|{_ACCEPTS_WARMLY})")
_TELL_ME = r"(?:traes?|das?|sacas?|preparas?|dices?|pones?|traigas?|(?:puedes?|podrias?) (?:traer|dar|decir|sacar|poner))"
_THE_BILL = (
    rf"(?:(?:cuando (?:puedas?|quieras?) (?:, )?)?(?:(?:(?:me|nos) )?{_TELL_ME} (?:la cuenta|el total|cuanto (?:es|te debo|le debo"
    r"|seria)(?: todo)?)|(?:me|nos) cobras?|cobr(?:a|e)(?:me|nos)|(?:la|mi) cuenta|cuanto (?:es|te debo|le debo|seria)(?: todo)?"
    r"|(?:(?:can (?:i|we) (?:have|get)|i'll take|bring (?:me|us)) )?(?:the|my) (?:bill|check))(?: cuando (?:puedas?|quieras?))?)"
)
_THATS_ALL = (
    r"(?:nada mas|no mas|(?:con )?eso (?:es todo|ya esta|basta|me basta|es suficiente)|es todo|solo eso|eso solo|ya(?: esta)?|listo"
    r"|that's (?:all|it)|that is all|that(?:'ll| will) be all|nothing else|just that|only that)"
)
_AND_WHY = (
    rf"(?:{_SOMEONE}|{_FOR_WHERE}|para (?:compartir|probar|los dos)|to share"
    r"|(?:que |porque )?(?:tengo|tenemos) (?:(?:mucha|muchisima|bastante|algo de|un poco de) )?(?:hambre|sed)"
    r"|(?:que |porque )?(?:me|nos) (?:gustan?|encantan?)(?: (?:mucho|muchisimo))?"
    r"|(?:que |porque )?(?:tienen?|se ven?) (?:(?:muy )?(?:buena|buenisima) pinta|(?:muy )?(?:ric[oa]s?|bien|buen[oa]s?|delicios[oa]s?))"
    r"|(?:i'm|we're|i am) (?:(?:so|very|really|a bit|a little|pretty) )?(?:hungry|thirsty|starving)"
    r"|i love (?:it|them|those|that)|(?:it |they |that )?looks? (?:so |really |very )?(?:good|great|delicious|nice|lovely|tasty))"
)
#: How a yes to an offer can go on, and still be one: "sí, y la cuenta", "sí, nada más", "sí, tengo hambre".
_YES_GOES_ON = _word_of(rf"(?P<and>(?:y|and) (?:ya )?(?:{_THE_BILL}|{_THATS_ALL}))|{_THATS_ALL}|{_AND_WHY}")
#: "Sí, luego.": a yes to another time.
_NOT_NOW = re.compile(
    r"(?<![a-z'])(?:(?<!hasta )(?<!desde )(?:luego|despues|mas tarde|manana)|otro (?:dia|momento)|en (?:otro|un) (?:momento|rato)|later|another (?:day|time)"
    r"|(?<!see you )tomorrow|spater|plus tard)(?![a-z'])"
)
#: "¿Por qué no?" says yes.
_WHY_NOT = re.compile(r"(?:¿ )?(?:y )?(?:por que no|why not|warum nicht|pourquoi pas)(?: \?)?")
_ENOUGH = re.compile(
    r"(?<![a-z'])(?:solo|solamente|nada|only|just|nothing|es todo|that's all|that is all|basta|estoy bien"
    r"|i'm (?:good|fine)|c'est tout|das ist alles|no)(?![a-z'])"
)
_DECLINED = re.compile(
    r"^ (?:(?:ay|uy|oh|eh|bueno|pues|ahora|hoy|mejor|creo que|de momento|por ahora|not|nah) |[,…] )*"
    r"(?:no|nope|nah|non|nein|not (?:now|today)|nothing)"
    rf"(?: (?:{_THANKS}|{_PLEASE}|nada mas|nada|ahora|hoy|estoy bien|asi esta bien|eso es todo|es todo|today|now"
    r"|that's (?:all|it)|i'm (?:good|fine)|[,.!…]))* $"
)
_YES_AFTER_ALL = re.compile(
    rf" (?:{_FIX}|bueno|pues|vale|no) (?:, )?(?:si|yes)(?: (?:que )?(?:me )?l[oa]s? (?:quiero|queremos))?"
    r"(?: [,.!…])* $"
)

#: Nothing but a turn to what comes next: "No.", "Perdón.", "No, espera."
_TURNING = _word_of(rf"(?P<turn>{_FIX}|no|non|nein)|ay|uy|huy|uf|eh|ah|oh|uh|um|bueno|pues|well|[,.!…¡]")
#: What takes back the sentence before it, and says why: "Un cortado... uy,
#: no, que luego no duermo."
_NO_TO_THAT = re.compile(
    r"^ (?P<ay>(?:(?:ay|uy|huy|uf|oh|ah|eh|bueno|espera|perdon) (?:, )?)*)(?:no|mejor no) (?:, )?"
    r"(?:que|porque|because|solo no)(?= )"
)
#: "Un cortado... no, nada."
_NOTHING_AFTER_ALL = re.compile(
    rf"^ (?:(?:ay|uy|huy|uf|oh|ah|eh|bueno|pues) (?:, )?)*(?:no (?:, )?)?(?:nada|mejor nada|never ?mind|nothing)"
    rf"(?: (?:nada|no|dejal[oa]|{_THANKS}|{_PLEASE}|[,.!…]))* $"
)
#: How a yes goes on: "vale, pero con aceite".
_AND_HOW = re.compile(
    r"^(?: ,)?(?: (?:pero|y|but|and))?(?: ,)? (?:con|sin|with|without|que (?:no )?(?:sea|este)|bien|muy|poco|sobre todo"
    r"|calient(?:es?|it[oa]s?)|templad[oa]s?|tibi[oa]s?|fri[oa]s?|fresquit[oa]s?|grandes?|pequen[oa]s?|median[oa]s?|dobles?|en (?:vaso|taza|copa|plato)"
    r"|rapid(?:o|ito)|hot|warm|cold|large|small|big|medium|quick(?:ly)?)"
    r"(?! (?:tarjeta|efectivo|card|cash)) "
)

#: "...pero que no esté muy caliente": how it is not to be, and no no.
_NOT_SO = re.compile(r" que no (?:sea|este)(?= )")

#: Taken out of a sentence to see whether it says anything besides its items.
_SAYS_NOTHING = tuple(
    re.compile(rf"(?<![a-z0-9'])(?:{pattern})(?![a-z0-9'])")
    for pattern in (
        _PLEASE, _THANKS, _POLITE_IF, _SOMEONE, _ASIDE, _FIX,
        r"si|y|e|and|et|und|con|with|el|la|los|las|the|le|les|tambien|also|too|solo|only|just|no se|eso"
        r"|s'il|vous|te|plait|ya|anymore|any more|after all|lo siento|nada mas|nothing else",
        _NUM,
    )
)

_STOPS = re.compile(r"\.{2,}|[;:…!?¿¡()—–]|(?<!\d)[.,]|[.,](?!\d)")
#: "Con limón y un cruasán": how the last one is wanted, and what else.
_HOW_THEN_WHAT = re.compile(
    rf"^(?P<how>(?: (?:si|no|yes|vale|ok|pues|bueno|mejor|{_PLEASE}|,))* (?:(?:con|sin|with|without)"
    rf" (?:(?:un poco de|mucha|mucho|poca|poco|a little|some|the|la|el) )?{GOES_WITH}(?:(?: ,)? (?:y|o|and|or) {GOES_WITH})?"
    r"|bien calientes?|muy calientes?|calientes?|fri[oa]s?|templad[oa]s?|hot|cold|verde|negro))"
    rf" (?=(?:y|and) (?:{_NUM}|otr[oa]s?|another) )"
)
#: "Si quiero un cruasán": a yes without its comma and its accent, unless the sentence goes on from the "if".
_YES_OR_IF = re.compile(rf"^(?: (?:pues|bueno|ay|ah|oh|hombre|claro|vale|venga|hola|{_PLEASE}|[,¡]))* si(?= (?!que |no |[,.!?…]))")
_JUST_ENDS = re.compile(rf"^(?: (?:{_PLEASE}|{_THANKS}|tambien|entonces|nada mas|{_FOR_WHERE}|[,.!]))* $")
#: "Quite la tostada": the polite form of "quita". Before anything else it may be the English word.
_POLITE_QUITA = re.compile(r"(?<![a-z'])quite(?= (?:el|la|los|las|un|una|uno|dos|tres|es[oa]s?|est[oa]s?|todo|lo) )")


def flat(folded: str) -> str:
    """``folded`` with one space around every word and stop, and one at each end.

    A comma or a full stop inside a figure ("1,80") is part of it. Quotation
    marks are left out: 'un "cortado"' is a cortado.
    """
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", folded)
    text = re.sub(r"\s-\s", " — ", text)
    text = re.sub(r"[\"«»]", " ", text)
    text = _STOPS.sub(lambda m: " … " if len(m.group(0)) > 1 else f" {m.group(0)} ", text)
    return " " + " ".join(text.split()) + " "


#: Asks for the words, and not for the thing: "¿cómo pido un café con leche?", 'how do you say "a tea" in Spanish?'
_HOW_TO_SAY = re.compile(
    r"(?<![a-z'])(?:como (?:(?:se|te|le|lo|la|os) )?(?:(?:puedo|podria|puede|debo|deberia|tengo que|tendria que|hay que|hago para) )?(?:(?:se|te|le|lo) )?"
    r"(?:pedir(?:te|le|se)?|pido|pide|piden|pedimos|decir(?:te|le|se)?|digo|dice|dicen|dirias?|llaman?|pronunciar?|pronuncio|escribe|escribo|escribir)"
    r"|how (?:do|can|would|should|could) (?:i|you|we|one) (?:say|ask for|order|pronounce|spell|write|request)|(?:what's|what is) the (?:spanish )?(?:word|name) for"
    r"|(?:(?:es|seria|esta) (?:correcto|bien|mejor|mal)|puedo|se puede|podria|deberia|(?:correct|okay|ok|right|fine|better) to|can i|should i) (?:decir|say)"
    r"|que (?:significa|quiere decir)|what does)(?= )(?! (?:[,.…?!]|eso|esto|it|that)(?= ))"
)


def asks_how_to_say(text: str) -> bool:
    """Whether the sentence ``text`` (``flat``) asks how something is said: what it names is no order, whatever the words."""
    return _HOW_TO_SAY.search(text) is not None


def only_turns(text: str) -> bool:
    """Whether the sentence ``text`` (``flat``) says nothing but that the next one puts something right."""
    at, turns = 0, False
    while True:
        found = _TURNING.match(text, at)
        if found is None:
            return turns and not text[at:].strip()
        at, turns = found.end(), turns or found.group("turn") is not None


#: Not decided after all, and nothing more to the sentence: "...no sé, déjame pensar", "...espera, que miro la carta". Not "...espera, dos".
_IN_DOUBT = (
    r"(?:(?:mm+|hm+|um+|uh+|ay|uy|eh|ah|a ver|pues|bueno|no|well|,|…) )*(?:no (?:lo )?se|no estoy (?:muy |del todo )?segur[oa]|no me decido|espera(?:me)?"
    r"|i don't know|i'm not (?:so )?sure|not (?:so )?sure|wait|hold on)(?: (?:[,.!…]|dejame|dejeme|deja|que|lo|me|pensar(?:l[oa]|melo)?|pienso|ver|veo|mirar"
    r"|miro|leo|la carta|el menu|la verdad|un (?:momento|momentito|segundo|poco)|por favor|perdon|aun|todavia|no se|no|let me|think|see|look|at the menu"
    r"|i need|a (?:moment|minute|second)|yet|please|sorry))* $"
)
_DOUBTS_IT = re.compile(rf"^ {_IN_DOUBT}")
_ENDS_IN_DOUBT = re.compile(rf" (?:,|…) {_IN_DOUBT}")


def takes_back(text: str, paused: bool) -> bool:
    """Whether the sentence ``text`` (``flat``) opens with a no to the one before it.

    ``paused``: that one trails off ("Un cortado..."). After a full stop a
    plain "no" may as well answer the character.
    """
    found = _NO_TO_THAT.match(text)
    if paused and (_NOTHING_AFTER_ALL.match(text) is not None or _DOUBTS_IT.match(text) is not None):
        return True
    return found is not None and (paused or bool(found.group("ay")))


#: "...pero mejor no.", "...no, mejor no.", "...but better not.", to the end of the sentence.
_THEN_NOT = re.compile(
    r"(?: (?:pero|but|mais|aber) (?:(?:hoy|ahora|creo que|la verdad|es que|al final|ya|today|now|maybe|actually|i think|i'd|i had) (?:, )?)*"
    r"(?:(?:mejor )?no(?: (?:l[oa]s? )?quiero)?|mejor (?:nada|l[oa]s? dejo|dejal[oa])|(?:better )?not|never ?mind|dejal[oa]|no importa|olvidal[oa]"
    r"|forget it|non|nein|lieber nicht)"
    r"| (?:mejor no|better not|never ?mind|(?:al final|on second thoughts?) (?:, )?(?:no|not))"
    r"| (?:bueno|no|well) (?:, )?(?:dejal[oa]|olvidal[oa]|forget it))"
    r"(?: (?:[,.!…]|gracias|muchas gracias|thanks|thank you|hoy|today|por (?:ahora|hoy)|de momento|for now|nada|no|perdon|lo siento|sorry"
    r"|(?:mejor|quiza|quizas|tal vez|maybe) (?=manana|otro|luego|mas|despues|another|later|tomorrow)"
    r"|manana|otro dia|otra vez|luego|mas tarde|despues|another (?:day|time)|later|tomorrow))* $"
)


#: What makes somebody think better of it, and no other order.
_SPEAKS_AGAINST = (
    r"(?:(?:que|porque|pues|es que|ya que|because|since|cause) )?(?:estoy (?:a dieta|llen[oa]|content[oa] asi)|engordan?|ya (?:he|hemos) (?:comido|desayunado|cenado|merendado"
    r"|bebido|tomado)|luego no (?:duermo|ceno|como)|(?:ya )?no (?:tengo|tenemos) (?:tanta |mucha |mucho )?(?:hambre|sed|dinero|tiempo)|tengo (?:prisa|que (?:cuidarme|irme))"
    r"|no (?:debo|deberia|puedo)|(?:me|nos) (?:sienta|cae|sientan|caen) (?:muy )?mal|es (?:muy )?tarde|es (?:muy |demasiado )?car[oa]|es (?:mucho|demasiado)"
    r"|i'm (?:on a diet|full|late|in a (?:hurry|rush))|i (?:shouldn't|can't|already ate|just ate)|i've (?:just )?(?:eaten|had enough)|it's (?:late|too (?:much|expensive|late))"
    r"|i (?:don't have|have no) (?:time|money))"
)
#: "...pero mejor no, que estoy a dieta.": the no, and then a sentence of its own, which may order something else.
_NOT_AND = re.compile(
    r"(?P<no>(?<![a-z'])(?:(?:mejor no|better not|never ?mind|mejor (?:nada|l[oa]s? dejo|dejal[oa])|al final,? no)(?![a-z'])"
    r"(?:,? (?:gracias|muchas gracias|thanks|thank you|perdon|lo siento|sorry)(?![a-z']))*(?:,(?! (?:(?:solo|mejor|just) )?(?:un[oa]?|dos|tres|one|two)[ .!]*$)"
    r"|(?= (?:que|porque|pues|es que|because|since) ))"
    rf"|(?:pero|but) (?:no|not)(?:,? (?:gracias|thanks|thank you))*(?:,(?= {_SPEAKS_AGAINST}(?![a-z']))|(?= (?:que|es que) {_SPEAKS_AGAINST}(?![a-z'])))))(?P<why> .*)$"
)
#: "Un cruasán. No, que estoy a dieta.": after a full stop, as a transcript has it, only a no that says why is one to the order.
_NO_THAT = re.compile(rf"^ (?:(?:ay|uy|ah|oh|bueno|pues|well|,) )*(?:no|nope)(?: ,)? {_SPEAKS_AGAINST}(?![a-z'])")


def second_thought(folded: str) -> Tuple[str, str]:
    """The sentence ``folded`` up to the no that takes it back, and what it goes on with: a reason, or another order."""
    found = _NOT_AND.search(folded)
    return (folded, "") if found is None else (folded[: found.end("no")].rstrip(", ") + ".", found.group("why").strip())


def says_why_not(text: str) -> bool:
    """Whether the sentence ``text`` (``flat``) opens with a no and says why: "No, que estoy a dieta", said of an order."""
    return _NO_THAT.match(text) is not None


def takes_itself_back(text: str) -> bool:
    """Whether the sentence ``text`` (``flat``) ends on a no to what it says: "quería un zumo, pero mejor no"."""
    return _THEN_NOT.search(text) is not None


def ends_in_doubt(text: str) -> bool:
    """Whether the sentence ``text`` (``flat``) ends undecided: "una tarta, no sé, déjame pensar"."""
    return _ENDS_IN_DOUBT.search(text) is not None


#: "Dos, no, perdón, tres.": a no, and what stands between it and the number that is right.
_NO_SORRY = re.compile(
    rf"(?<= no)(?: ,)?(?: (?:perdon|perdona|perdone|digo|espera|espere|no|un (?:momento|segundo)|quiero decir|mejor dicho|lo siento|sorry|wait|hold on|i mean)(?: ,)?)+"
    rf"(?= {_NUM} (?:[,.!…]|por favor|porfa|gracias|please|thanks))"
)


def without_sorry(text: str) -> str:
    """``text`` (``flat``) with "no, perdón, tres" as "no, tres"."""
    return _NO_SORRY.sub(" ,", text)


def _number(word: str) -> int:
    """``word`` as a quantity; ``0`` is one the bill does not take."""
    if word.isdigit():
        return int(word) if 0 < int(word) <= MOST_OF_ONE else 0
    return QUANTITIES[word]


def shared_out(order: Order, text: str) -> str:
    """``text`` (``flat``) with "uno para mí y otro para ella" as the "2" that it comes to.

    After a number it says whose those are, and is left out: "dos, uno para
    mí y otro para ella" is two. One share by itself is left as it is.
    """
    def added(found: Match[str]) -> str:
        groups = found.groupdict()
        shares = list(_IN_A_SHARE.finditer(f" {groups['shares']} "))
        count = sum(_number(each.group("n")) if each.group("n") else 1 for each in shares)
        if groups.get("total") is None:
            named = len(shares) < 2 or with_families(order, text[: found.start()] + " ")
            return found.group(0) if named else f" {count}"
        total = _number(groups["total"])
        if groups.get("first") is not None:
            # Of two people, and not "un té para mí, uno para llevar".
            two = re.search(_FOR_ONE, groups["shares"]) and re.search(_SOMEONE, groups["first"] + groups["shares"])
            return f" {total + count}{groups['of']}" if total and (two or len(shares) > 1) else found.group(0)
        return f" {groups['total']}{groups['of']}{groups['all'] or ''}" if count <= total else found.group(0)

    text = _WHOM_FIRST.sub(r" \g<n> \g<whom>", text)
    for pattern in _SHARED_OUT:
        text = pattern.sub(added, text)
    return text


def _own_clause(left: str) -> str:
    """The words of ``left`` back to its last stop or comma."""
    return " " + re.split(r"[,;:….!?¿¡()—–]", left)[-1].strip() + " "


def _leave_out(text: str) -> str:
    """What ``text`` says besides words that order nothing and change nothing."""
    words = " " + text.strip() + " "
    for pattern in _SAYS_NOTHING:
        words = pattern.sub(" ", words)
    return re.sub(r"[^a-z0-9']+", " ", words).strip()


# ---------------------------------------------------------------------------
# What leads up to a name, and what follows it
# ---------------------------------------------------------------------------

# What the words before a name turn out to be, besides ``DROP`` and ``NO``.
_ASKED = "asked"        # a word that asks for it: "quisiera un cortado"
_OPEN = "open"          # nothing but the name, and how many: "Un cortado, por favor."
_LISTED = "listed"      # it goes on from the item before it: "y un té"
_REFERRED = "referred"  # "de la tarta", "con el café"
_PAID = "paid"          # what was ordered, or is being paid: "me cobras el café"
_COUNTED = "counted"    # "son dos cafés con leche"
_LIKED = "liked"        # "me gusta un cortado"
_MISSED = "missed"      # "falta la tostada"
_SPARED = "spared"      # "quita todo menos el té"
_SWAPPED = "swapped"    # "cámbiame el zumo..."
_FOR_THAT = "for that"  # "...cámbiamelo por un té"
_UNKNOWN = "unknown"    # a word the reader does not know: it takes nothing from it


@dataclass
class _Lead:
    """What stands before a name, and what it makes of the item."""

    kind: str = _UNKNOWN
    count: Optional[int] = None
    #: Some of them, and not how many: "unos cruasanes".
    some: bool = False
    definite: bool = False
    more: bool = False
    #: "Para mi amiga": one more, and so is what is listed after it.
    theirs: bool = False
    only: bool = False
    affirmed: bool = False
    #: The words themselves.
    said: str = ""
    #: A word of correction, or a "no," of its own, stands before it.
    fixes: bool = False
    #: That "no,".
    refuses: bool = False
    also: bool = False
    #: "and", "or", "nor", "with" or ",": how it goes on from the item before it.
    joint: str = ""
    #: A question can ask for the item with these words.
    request: bool = False
    #: "Prefiero", "mejor", "en vez de": what it is compared with makes way for it.
    prefers: bool = False
    #: The preposition it hangs on: "por", "que", "de".
    refers: str = ""
    #: It says that the item was never ordered: "no he pedido un zumo".
    mistaken: bool = False
    #: The line says yes before it goes on: "Sí, y una magdalena."
    yes: bool = False
    #: In place of something the line does not name: "ay, no, un té".
    instead: bool = False
    #: "Quería decir un té", and "lo siento, un té".
    wrong: bool = False
    sorry: bool = False
    #: "Cóbrame un té": asks for it, if it is not on the bill.
    charges: bool = False
    #: "Me encantaría": what comes after it may still turn it down.
    wishes: bool = False
    #: Only the rest of the name was said: "con leche" (``PUT_BACK``).
    part: bool = False
    #: As many as are left of what was asked for: "y el otro solo" (``WHAT_IS_LEFT``).
    rest: bool = False
    #: "No el café está bien": the no may well be one of its own, which has lost its comma.
    apart: bool = False
    #: Where in the lead its own words start. What is before them is not about it.
    starts: int = 0


@dataclass
class _After:
    """What follows a name, up to the next one."""

    #: ``NO``, ``DROP``, ``YES``, ``WANT``, ``WHAT`` (it is asked about),
    #: ``NAME`` (something is said of it), ``KEEP`` (it was ordered before) or ``NOT_SOLD``.
    kind: str = ""
    count: Optional[int] = None
    more: bool = False
    #: For somebody else, which is one more too.
    theirs: bool = False
    #: "Con hielo", "muy caliente": how it is wanted.
    described: bool = False
    #: Nothing more is said of it in its clause.
    ends: bool = True
    #: Its clause is complete: what follows is a new one.
    closed: bool = False
    #: "Quítalos": the whole list.
    many: bool = False
    #: The no came after a pause: "un zumo, no, un té" takes back what was being ordered.
    paused: bool = False
    #: "Tres cortados, no, dos, y un zumo": the number that stands.
    recount: Optional[int] = None
    #: "Un cruasán, no dos."
    only: bool = False
    single: bool = False
    #: "Para cada uno", and "para todos".
    each: bool = False
    shared: bool = False
    #: "La tarta me gusta": a matter of taste.
    taste: bool = False
    #: "¿Cuánto cuesta?"
    price: bool = False
    #: What is left of the words after it.
    rest: str = " "


#: How far back from a name its lead is read, in characters. No order takes this many words to get to.
_FAR_ENOUGH = 300

#: How many there are, said of what is on the bill: "son dos cafés con leche".
_THERE_ARE = _ends(r"(?:son|eran|serian|they are|it's|that's|make (?:it|that|them))")
_MAKE_IT = re.compile(r"(?<![a-z'])make (?:it|that)(?![a-z'])")


def _count(lead: _Lead, left: str) -> str:
    """Take how many, and the article, off the end of ``left``."""
    if left.endswith(f" {PUT_BACK} "):
        lead.part, left = True, left[: -len(PUT_BACK) - 1]
    if left.endswith(f" {WHAT_IS_LEFT} "):
        lead.part = lead.rest = True
        left = left[: -len(WHAT_IS_LEFT) - 1]
    for pattern in (_ADJECTIVE, _CONTAINER, _ADJECTIVE):
        found = pattern.search(left)
        if found is not None:
            left = left[:found.start()]
    found = _ONLY_ONE.search(left)
    if found is not None:
        lead.only, left = True, left[:found.start()]
    dozen, several = _DOZEN_BEFORE.search(left), _OF_THE.search(left)
    big, number = _BIG_BEFORE.search(left), _NUM_BEFORE.search(left)
    some = _ABOUT_SO_MANY.search(left) or _SOME.search(left)
    if dozen is not None:
        times = _number(dozen.group("times")) if dozen.group("times") else 1
        each = 2 if dozen.group("dozen") is None else 6 if dozen.group("half") else 12 * times
        lead.count, left = each if each <= MOST_OF_ONE else 0, left[:dozen.start()]
    elif several is not None:
        lead.count, lead.definite, left = _number(several.group("n")), True, left[:several.start()]
    elif big is not None:
        lead.count, left = 0, left[:big.start()]
    elif some is not None:  # before the number: "dos o tres" ends in one
        lead.some, left = True, left[:some.start()]
    elif number is not None:
        lead.count, left = _number(number.group("n")), left[:number.start()]
    found = _MORE_BEFORE.search(left)
    if found is not None:
        lead.more, left = True, left[:found.start()]
        found = _NUM_BEFORE.search(left)
        if lead.count is None and found is not None:
            lead.count, left = _number(found.group("n")), left[:found.start()]
        lead.count = 1 if lead.count is None else lead.count
    if left.endswith((" del ", " al ")):
        lead.definite, left = True, left[:-2] + " "  # "del zumo" is "de" and "el zumo"
    else:
        found = (_THE if lead.count is None and not lead.some else _THE_MANY).search(left)
        if found is not None and not left.endswith((" para mi ", " a mi ", " de mi ")):
            lead.definite, left = True, left[:found.start()]
    return left


class SpacedReader:
    """Reads the sentences of a line, with the scenario's own words added to the usual ones."""

    def __init__(self, order: Order):
        self.order = order
        frames = [flat(fold(frame).rstrip("?？ ")).strip() for frame in order.frames if fold(frame).isascii()]
        asking = "(?:" + "|".join([*(re.escape(frame) for frame in frames), _ASKING]) + ")"
        self.ask = _ends(f"(?:(?P<them>{_ASKING_FOR_THEM})|{asking})")
        self.ask_after = re.compile(rf"^ (?:, )?{asking}(?: yo| ich)?(?= (?:[,.!?]|{_PLEASE}|{_THANKS})| $)")
        self.asks_anew = re.compile(rf"^ (?:pero |mejor |but )?{asking} (?:{_NUM}|otr[oa]s?|el|la|los|las|the|another) ")
        self.asks_about = [
            re.compile(rf"^ (?:, )?{re.escape(flat(fold(phrase)).strip())}(?![a-z0-9'])")
            for phrase in order.asking if fold(phrase).isascii()
        ]

    def read(self, text: str, question: bool, so_far: SoFar) -> List[Heard]:
        """What the sentence ``text`` (``flat``) does, in the order it says it.

        Some words mean another thing for an item that is on the bill
        (``so_far``), and a name can be said in part (``bill_families.put_back``).
        """
        text = _POLITE_QUITA.sub("quita", put_back(self.order, text, so_far))
        text = _HOW_THEN_WHAT.sub(r"\g<how> , ", text)
        named = with_families(self.order, text)
        if not named:
            return loose(text)
        sentence = _Sentence(self, text, named, question, so_far.on_bill)
        yes = _YES_OR_IF.match(text) if not question else None
        if yes is not None:
            text = f"{text[:yes.end()]} ,{text[yes.end():]}"
            other = _Sentence(self, text, with_families(self.order, text), question, so_far.on_bill)
            sentence = other if other.bare and _JUST_ENDS.match(other.between[-1]) else sentence
        return sentence.heard()

    # -- before the name ----------------------------------------------------

    def lead(self, text: str, first: bool) -> _Lead:
        """What ``text``, the words before a name, make of the item.

        ``first``: no item stands before it in the sentence. If one does,
        ``text`` starts where what is said of that one ends.
        """
        if len(text) > _FAR_ENOUGH:
            text = " " + text[-_FAR_ENOUGH:].partition(" ")[2]
        out = _Lead(said=text)
        left = _count(out, text)
        if (
            _LOOK_AT.search(left) and out.definite and out.count is None
            or _THAT_IS.search(left) and out.count in (None, 1) and not out.more
        ):
            out.starts = len(left)
            return out  # "qué tal la tarta", "ah, eso es una napolitana"
        out.instead = _AY_NO.search(left) is not None
        crossed = linked = governed = False
        while True:
            out.starts = len(left)
            if left == " ":
                if not governed:
                    out.kind = _OPEN if first else _LISTED
                break
            if _THAT_BEFORE.search(left) is not None:
                # "Quita eso, solo un té": the cancel has an object of its own.
                if not governed:
                    out.kind = _OPEN
                break
            found = _NEW_CLAUSE.search(left)
            if found is not None:
                if not governed:
                    # "He comido mucho: un cruasán y una tostada."
                    clause = _own_clause(left[:found.start()]) if found.group(0) == ": " else ""
                    told = _ANOTHER_TIME.search(clause) and not _THE_USUAL.search(clause)
                    out.kind = _UNKNOWN if told else _OPEN
                    out.theirs = found.group(0) == ": " and _THEIRS_OPENS.search(left[:found.start()]) is not None
                break
            found = _COMMA.search(left)
            if found is not None:
                crossed = True
                if not governed:
                    out.joint = out.joint or ","
                left = left[:found.start()]
                continue
            if not governed:
                before = self._governor(out, left, crossed, linked)
                if before is not None:
                    governed, left = True, before
                    if out.kind != _ASKED:
                        if _COMMA.search(left):
                            out.joint = out.joint or ","
                        out.starts = len(left)
                        break
                    continue
                found = _LINK_BEFORE.search(left)
                if found is not None and not _ASIDE_BEFORE.search(left):  # "para beber, un zumo"
                    linked, left = True, left[:found.start()]
                    continue
            step = self._aside(out, left, governed, first)
            if step is not None:
                left, crossed = step[0], crossed or step[1]
                continue
            if governed:
                break  # what stands before the frame has been looked at
            if linked:
                out.kind = _UNKNOWN  # "tomar un café es un placer"
                break
            found = _WITH_BEFORE.search(left)
            if found is not None and not first and not out.definite and left[:found.start()] == " ":
                out.kind, out.joint, out.starts = _LISTED, "with", 0
                break
            found = _REFERS.search(left)
            if found is not None and not crossed:
                out.kind, out.refers, out.starts = _REFERRED, found.group(0).strip(), found.start()
                break
            # A word the reader does not know. Past a comma, or an "and", it
            # belongs to what was said before.
            if first and out.joint in ("and", "or", "with") and not crossed:
                out.kind = _ASKED if self._asks_in(_own_clause(left)) else _UNKNOWN
                if out.kind == _UNKNOWN and out.joint == "and" and (_COUNTED_THING.search(left) or _BILL_OR_MENU.search(left)):
                    out.kind = _OPEN
            elif crossed or out.joint:
                out.kind = _OPEN if first else _LISTED
            else:
                out.kind = _UNKNOWN
            break
        if out.kind == _OPEN and _ONLY_ANOTHER_TIME.search(left.rstrip(", ") + " "):
            out.kind = _UNKNOWN
        if out.refuses and out.prefers or _NOT_MINE.search(left.rstrip(", ") + " "):
            out.instead = True  # "no, mejor un té", "no es lo que he pedido, quería un té"
        return out

    def _asks_in(self, clause: str) -> bool:
        """Whether ``clause`` asks for something: "quiero azúcar", in "quiero azúcar y un cortado"."""
        words = clause.split()
        for end in range(len(words), 0, -1):
            start = " " + " ".join(words[:end]) + " "
            found = self.ask.search(start)
            if found is not None:
                return self._sense(start[:found.start()]) == _ASKED
        return False

    @staticmethod
    def _sense(before: str) -> str:
        """What the words before a frame leave of it: ``_ASKED``, ``NO``, ``DROP`` or ``_UNKNOWN``."""
        clause = _own_clause(before)
        if _WHY_NOT_ASK.search(clause) is not None:
            return _ASKED
        refused = _NOT_BEFORE.search(clause)
        if refused is not None:
            return DROP if refused.group("no") == "ya no" else NO
        said = re.sub(_POLITE_IF, " ", clause)
        if _NOT_FOR_NOW.search(said) or _ANOTHER_TIME.search(said):
            return _UNKNOWN
        if _ONLY_ANOTHER_TIME.search(before.rstrip(", ") + " "):
            return _UNKNOWN
        return _ASKED

    def _governor(self, out: _Lead, left: str, crossed: bool, linked: bool) -> Optional[str]:
        """Read the word that says what is done with the item, if ``left`` ends in one.

        Sets ``out.kind``, and returns what stands before that word.
        """
        found = _SWAP_THAT_BEFORE.search(left)
        if found is not None:
            before = left[:found.start()]
            out.kind = _UNKNOWN if _NOT_BEFORE.search(before) else _FOR_THAT
            return before
        found = _NO_WITH_BEFORE.search(left)
        if (
            found is not None and not linked and not re.search(r"(?<![a-z'])ya no [a-z ]*$", left)
            and not re.search(r"(?<![a-z'])(?:por que|why) $", left[:found.start()])
        ):
            before, words = left[:found.start()], found.group(0)
            clause = re.sub(_POLITE_IF, " ", _own_clause(before))
            whole = re.match(r"(?:todo|todos|everything|all) ", words) is not None
            if _NOT_FOR_NOW.search(clause):
                out.kind = _UNKNOWN
            elif whole and re.search(rf"(?<![a-z'])(?:{_CANCEL}|{_CANCEL_IT}) $", before):
                out.kind = _UNKNOWN if _NOT_BEFORE.search(before) else _SPARED
            else:
                out.kind = NO
                out.mistaken = re.search(r"ped(?!ir)|order|ask|era|\bes\b|son|queria", words) is not None
            return before
        found = _INSTEAD_BEFORE.search(left)
        if found is not None:
            out.kind, out.prefers = DROP, True
            return left[:found.start()]
        found = _CANCEL_BEFORE.search(left)
        if found is not None:
            before = left[:found.start()]
            hypothetical = re.search(r"(?<![a-z'])(?:si|if|cuanto|how much) $", before)
            # "Don't cancel the coffee", "¿y si quitamos el zumo?"
            out.kind = _UNKNOWN if _NOT_BEFORE.search(before) or hypothetical else DROP
            return before
        found = self.ask.search(left)
        if found is not None:
            before, words = left[:found.start()], found.group(0)
            out.kind = self._sense(before)
            out.request = _REQUEST.match(words) is not None or found.group("them") is not None
            out.request = out.request or _WHY_NOT_ASK.search(before) is not None
            out.prefers = out.prefers or re.match(r" ?prefi?er", words) is not None
            out.wishes = re.search(r"encantaria|gustaria|apeteceria|(?:'d|would)(?: [a-z]+)* (?:love|like)", words) is not None
            if found.group("them") or re.match(r"(?:quieren?|wants?) ", words) and _THEY_WANT.search(before):
                out.theirs = True
            return before
        found = _I_TAKE.search(left)
        if found is not None:
            out.kind = _ASKED
            return left[:found.start("take")]
        found = _LIKING_BEFORE.search(left)
        if found is not None and not linked:
            out.kind = _LIKED if self._sense(left[:found.start()]) == _ASKED else _UNKNOWN
            return left[:found.start()]
        found = _MISSING_BEFORE.search(left)
        if found is not None and not linked:
            out.kind = _MISSED if self._sense(left[:found.start()]) == _ASKED else _UNKNOWN
            return left[:found.start()]
        if linked:
            return None
        found = _SWAP_BEFORE.search(left)
        if found is not None:
            before = left[:found.start()]
            out.kind = _UNKNOWN if _NOT_BEFORE.search(before) else _SWAPPED
            return before
        found = _THERE_ARE.search(left)
        if found is not None and out.count and not crossed:
            # "Cuánto son dos cortados" asks a price.
            asks = re.search(r"(?<![a-z'])(?:cuanto|how much) $", left[:found.start()]) is not None
            out.kind = _UNKNOWN if asks else _COUNTED
            return left[:found.start()]
        found = _PAYING_BEFORE.search(left)
        if found is not None and not crossed:
            # "Ayer tomé un zumo" is not the one on the bill.
            out.kind = _UNKNOWN if _ANOTHER_TIME.search(_own_clause(left[:found.start()])) else _PAID
            out.charges = "cobr" in found.group(0)
            return left[:found.start()]
        found = _NO_BEFORE.search(left)
        if found is not None:
            word = found.group(0).strip()
            if word in ("ni", "nor", "neither"):
                out.kind, out.joint = NO, "nor"
                return left[:found.start()]
            answers = word in ("no", "not", "non", "nein")
            if not crossed and not (answers and (out.fixes or out.only)):  # "no, solo el café", without its comma
                out.kind = NO
                out.apart = answers and word != "not" and out.definite and not _leave_out(left[:found.start()])
                return left[:found.start()]
        return None

    @staticmethod
    def _aside(out: _Lead, left: str, governed: bool, first: bool) -> Optional[Tuple[str, bool]]:
        """Take one word, or phrase, that does nothing with the item off the end of ``left``.

        Returns what is left, and whether a clause may have ended there.
        """
        found = _SOMEONE_BEFORE.search(left)
        if found is not None:
            out.theirs = True
            return left[:found.start()], False
        found = _THEY_TOO.search(left) if out.count and not governed else None
        if found is not None and not (out.more and found.group("who") == "el"):
            out.theirs = True
            return left[:found.start("who")], False
        found = _FIX_BEFORE.search(left)
        if found is not None:
            before, word = left[:found.start()], found.group(0).strip()
            rather = word in ("mejor", "better", "lieber", "plutot", "rather", "instead")
            out.fixes, out.prefers = True, out.prefers or rather
            out.wrong = out.wrong or _WRONG_WORD.fullmatch(word) is not None
            out.sorry = out.sorry or word in ("perdon", "lo siento", "lo siento mucho", "sorry", "pardon", "entschuldigung", "o sea", "es decir")
            # "O mejor un té": it is put in the place of the one before, not beside it.
            either = re.search(r"(?<![a-z'])(?:o|u|or|ou|oder) (?:, )?$", before)
            return before[:either.start()] if either is not None else before, not rather
        for pattern, flag in ((_ONLY_BEFORE, "only"), (_ALSO_BEFORE, "also"), (_YES_BEFORE, "affirmed")):
            found = pattern.search(left)
            if found is not None:
                if flag == "affirmed" and (out.joint == "and" or out.also):
                    out.yes = True
                setattr(out, flag, True)
                return left[:found.start()], False
        found = _ASIDE_BEFORE.search(left)
        if found is not None:
            if out.joint == "and" and _ACCEPTS_AND.search(left) is not None:
                out.yes = True  # "Vale, y un zumo."
            return left[:found.start()], re.match(_THANKS, found.group(0)) is not None
        found = _ANSWERS_NO.search(left)
        if found is not None:
            # Past a comma, a no answers or takes back what came before. "No, no... bueno, sí, un té" is a yes.
            if not out.affirmed:
                out.fixes = out.refuses = True
            return left[:found.start()], True
        found = _AND_BEFORE.search(left)
        if found is not None:
            if governed:
                out.also = True
            else:
                out.joint = "and"
            return left[:found.start()], False
        if governed:
            return None
        found = _OR_BEFORE.search(left)
        if found is not None:
            out.joint = "or"
            return left[:found.start()], False
        if not first and out.count and left in (" mas ", " plus "):
            out.joint = "and"  # "un cortado más un cruasán"
            return " ", False
        return None

    # -- after the name -----------------------------------------------------

    def after(self, name: Named, text: str, follows: bool, counted: bool) -> _After:
        """What ``text``, the words after a name, say of the item.

        ``follows``: another item comes after them. ``counted``: how many was
        said before the name.
        """
        out = _After()
        if _another_kind(name.item, name.name, text):
            out.kind, out.closed, out.rest = NOT_SOLD, True, text
            return out
        left = text
        while True:
            found = _MORE_AFTER.search(left)
            if found is not None and not (follows and re.match(rf"^ (?:{_NUM} )?$", left[found.end():])):
                out.more, left = True, left[found.end():]
                continue
            found = _SOMEONE_AFTER.search(left)
            if found is not None:
                out.more = out.theirs = True
                left = left[found.end():]
                continue
            found = _EACH_AFTER.search(left)
            if found is not None:
                out.each, left = True, left[found.end():]
                out.shared = (found.group("all") or found.group("all_of_us")) is not None
                continue
            found = _FOR_ME_AFTER.search(left) or _FINE_AFTER.search(left)
            if found is not None:
                left = left[found.end():]
                continue
            found = _ONLY_AFTER.search(left)
            if found is not None and counted and not takes_milk(self.order, name.item.id):
                out.only, out.single, left = True, True, left[found.end():]
                continue
            found = _HOW_IT_IS.search(left)
            if found is not None and _LESS_AFTER.search(left) is None:
                out.described, left = True, left[found.end():]
                continue
            break
        found = _COUNT_AFTER.search(left)
        if found is not None and not counted and not (follows and left[found.end():] == " "):
            out.count, left = _number(found.group("n")), left[found.end():]
        out.rest = left
        found = _NOT_SO_MANY.search(left)
        if found is not None and not (follows and left[found.end():] == " "):
            out.only, out.rest = True, left[found.end():]
            return out
        if not follows and _SET_AFTER.search(left):
            return out  # ``loose`` reads the number
        found = OR_SO_MANY.match(left)
        if found is not None and (found.group("maybe") or not left.startswith(" , ")) and left[found.end():] != " ":
            out.recount, out.rest = 0, left[found.end():]
            return out
        found = _RECOUNTED_AFTER.search(left) if follows else None
        if found is not None:
            out.recount, out.rest = _number(found.group("n")), left[found.end():]
            return out
        found = _LESS_AFTER.search(left)
        if found is not None:
            out.kind, out.rest = DROP, left[found.end():]
            return out
        found = _DROPPED_AFTER.search(left)
        if found is not None:
            out.kind, out.closed, out.rest = DROP, True, left[found.end():]
            out.many = re.search(r"(?:l[oa]s|them|those)$", found.group("that") or "") is not None
            return out
        found = _REFUSED_AFTER.search(left)
        if found is not None and not left[found.end():].startswith(" ?"):
            out.closed = True
            out.rest = left[found.end():]
            if found.group("ends") is not None:
                tail = found.group("ends")
                ending = _NOTHING_ELSE.search(tail)
                if ending is None:
                    out.kind = NAME  # "no lo quiero muy caliente"
                    return out
                out.rest = tail[ending.end():]
            out.kind, out.paused = NO, found.group("pause") is not None
            return out
        for pattern, kind in (
            (_YES_AFTER, YES), (_ORDERED_BEFORE, KEEP), (_ASKED_AFTER, WHAT), (_TASTE_AFTER, NAME), (_IS_AFTER, NAME),
            (_ELSEWHERE_AFTER, NAME),
            *((pattern, WHAT) for pattern in self.asks_about),
        ):
            found = pattern.search(left)
            if found is not None:
                out.kind, out.closed, out.rest = kind, True, left[found.end():]
                out.taste, out.price = pattern is _TASTE_AFTER, _COSTS_AFTER.search(left) is not None
                return out
        if self.ask_after.search(left) is not None:
            out.kind = WANT  # "un cortado quiero"
            return out
        if self.asks_anew.match(left) is not None:
            out.closed = True  # "no quiero la magdalena quiero un cortado", as a transcript may have it
            return out
        clause = re.split(r" (?=(?:[,;:….!?¿—]|(?:y|e|o|u|ni|and|or|nor|pero|but|sino|et|und)(?![a-z'])))", left, maxsplit=1)
        out.ends = not _leave_out(clause[0])
        out.closed = not out.ends and len(clause) > 1
        return out


#: These read the words of a lead: they are the same whatever the scenario.
_SWAP_THAT_BEFORE = _ends(_SWAP_THAT)
_SWAP_BEFORE = _ends(_SWAP)
_INSTEAD_BEFORE = _ends(_INSTEAD)
_CANCEL_BEFORE = _ends(_CANCEL)
_PAYING_BEFORE = _ends(_PAYING)
_LIKING_BEFORE = _ends(_LIKING)
_MISSING_BEFORE = _ends(_MISSING)
_NO_WITH_BEFORE = _ends(_NO_WITH)
_NO_BEFORE = _ends(_NO_WORD)
_ONLY_BEFORE = _ends(
    r"(?:solo|solamente|unicamente|tan solo|only|just|seulement|nur|(?:no (?:quiero|queremos|necesito) )?nada mas que)"
)
_ANSWERS_NO = _ends(r"(?:no|not|nope|nah|non|nein)")
_THAT_BEFORE = _ends(_CANCEL_THAT)
#: Said of nearly anything: "un zumo con hielo", "una tarta con leche" are the item all the same.
_WITH_ANYTHING = frozenset({
    "la", "el", "los", "las", "mi", "the", "hielo", "azucar", "leche", "limon", "ice", "sugar", "milk", "lemon",
    "miel", "sacarina", "canela", "agua", "honey", "cuidado", "mucho", "mucha", "poco", "poca", "bastante", "mas", "more",
    "cuenta", "lista", "pedido", "orden", "bill", "list", "order",
    # Where it is from, or what it is for: "la tarta de la casa", "una tostada de desayuno".
    "casa", "siempre", "hoy", "dia", "aqui", "verdad", "algo", "que", "cual", "tu", "su", "nuestro", "nuestra", "vuestro", "vuestra",
    "postre", "desayuno", "almuerzo", "merienda", "cena", "house", "today", "breakfast", "lunch", "dessert",
})


def take_count(lead: str) -> Tuple[Optional[int], bool, str]:
    """How many a lead (``flat``) says, whether it asks for one more, and what is left of it. ``0`` is "some"."""
    out = _Lead()
    left = _count(out, lead)
    return 0 if out.some else out.count, out.more, left


def so_many(text: str) -> Optional[int]:
    """The first number in ``text`` (``flat``): "¿te pongo dos?"."""
    found = _SO_MANY.search(text)
    if found is None:
        return None
    return 2 if found.group("n") is None else _number(found.group("n"))


def another_kind(name: Named, text: str) -> bool:
    """Whether ``text``, what follows ``name``, makes it something the menu does not have."""
    return _another_kind(name.item, name.name, text)


def _another_kind(item: OrderItem, name: str, text: str) -> bool:
    return what_kind(item, name, text) is not None


def what_kind(item: OrderItem, name: str, text: str) -> Optional[str]:
    """What follows ``name`` and makes it something the menu does not have, or None.

    "Zumo" alone is the menu's "zumo de naranja"; "zumo de manzana" is not.
    """
    known = {fold(item.label), *(fold(phrase) for phrase in item.phrases)}
    short = {name, re.sub(r"s(?= |$)", "", name), re.sub(r"es(?= |$)", "", name)}
    longer = [full[len(part):].split() for full in known for part in short if full.startswith(part + " ")]
    longer = [words for words in longer if len(words) > 1 and words[0] in ("de", "con", "of", "with", "al", "a")]
    found = re.match(r"^ (de|con|of|with|al|a) (?:(?:la|el|los|las) )?([a-z']+) ", text)
    if not longer or found is None or found.group(1) not in {words[0] for words in longer}:
        return None
    word = found.group(2)
    return None if word in _WITH_ANYTHING or word in QUANTITIES or any(word in words for words in longer) else word


# ---------------------------------------------------------------------------
# A sentence that names items
# ---------------------------------------------------------------------------


class _Sentence:
    """One sentence that names items: what leads up to each, what follows it, and what it makes of it."""

    def __init__(
        self, reader: SpacedReader, text: str, named: Sequence[Named], question: bool, on_bill: Mapping[str, int],
    ):
        self.text, self.named, self.on_bill = text, named, on_bill
        self.asked = _questioned(text, named, question)
        self.polite = re.search(rf"(?<![a-z'])(?:{_PLEASE}|{_POLITE_IF})(?![a-z'])", text) is not None
        self.leads: List[_Lead] = []
        self.afters: List[_After] = []
        #: What stands before each item and is not about it, and after the last one.
        self.between: List[str] = []
        #: What stands between each item and the next, or the end.
        self.gaps: List[str] = []
        before = text[: named[0].start]
        for index, name in enumerate(named):
            lead = reader.lead(before, first=index == 0)
            follows = index + 1 < len(named)
            gap = text[name.end: named[index + 1].start if follows else len(text)]
            after = reader.after(name, gap, follows, lead.count is not None or lead.some)
            self.leads.append(lead)
            self.afters.append(after)
            self.gaps.append(gap)
            self.between.append(before[: lead.starts])
            before = after.rest or " "
        self.between.append(before)
        #: Every word of it is accounted for: there is nothing in it but its items.
        self.bare = not _leave_out(" ".join(self.between))
        #: What each lead comes to, once a list has been followed back.
        self.kinds: List[str] = []
        self.said: List[Said] = []

    def heard(self) -> List[Heard]:
        for index in range(len(self.named)):
            self.kinds.append(self._kind(index))
            self.said.append(self._item(index))
        self._settle()
        out: List[Heard] = []
        if self.leads[0].yes:
            out.append(Loose(YES, firm=True))
        if self.leads[0].joint == "and" or self.leads[0].also:
            out.extend(_place_or_both(self.between[0]))  # "En su lugar, y una magdalena."
        spared = tuple(entry.item for entry, kind in zip(self.said, self.kinds) if kind == _SPARED)
        if spared:
            out.append(Loose(CLEAR, but=spared))
        for index, entry in enumerate(self.said):
            ahead = loose(self.between[index], within=True) if not spared else []
            if not index and self.kinds[0] == _UNKNOWN and entry.does == NAME and entry.joined and entry.count and not (
                entry.other or entry.unclear or self.asked[0] or self.afters[0].kind
            ) and any(isinstance(said, Loose) and said.does == TAKE and said.count for said in ahead):
                entry.does = WANT  # "¿Te pongo un cruasán?" "Uno y un té."
            out.extend(ahead)
            if self.leads[index].kind == _FOR_THAT and not index:
                out.append(Loose(BACK, one=True, swaps=True))
            out.append(entry)
        out.extend(loose(self.between[-1], within=True))
        return out

    def _kind(self, index: int) -> str:
        """What the words before item ``index`` make of it, going by the item before it in a list."""
        lead = self.leads[index]
        if lead.kind != _LISTED:
            return lead.kind
        led, kind = self.leads[index - 1], self.kinds[index - 1]
        before, behind = self.said[index - 1], self.afters[index - 1]
        counted = lead.count is not None
        lead.request = lead.request or led.request
        if lead.joint == "or":
            return NO if before.does == NO else _UNKNOWN
        if lead.fixes and lead.joint != "and":
            return _OPEN
        if behind.closed or kind == _REFERRED and lead.joint == ",":
            return _OPEN
        if kind == _SPARED:
            return _SPARED
        if before.does == WANT or before.unclear == HOW_MANY:
            return _ASKED
        if before.does == KEEP:
            return _PAID if kind == _PAID or kind == NO else _OPEN  # "no el café y el zumo", with both there
        # How the list ends: "ni" makes one no of all of it.
        last = lead.joint
        for later in self.leads[index + 1:]:
            if later.kind != _LISTED and later.joint != "nor":
                break
            last = later.joint
        alike = counted == (led.count is not None)
        if before.does == NO and behind.kind != NO:
            listed = lead.joint == "and" and alike or lead.joint == "," and last in ("nor", "or")
            return NO if listed else _OPEN
        if before.does == DROP and behind.kind != DROP:
            on_bill = self.named[index].item.id in self.on_bill
            if lead.joint == "and" and (alike or on_bill) or (
                # "Quita el zumo, la napolitana y el té." After "en vez de" a new clause starts.
                lead.joint == "," and alike and last == "and" and kind == DROP and not led.prefers
            ):
                return DROP
            return _OPEN
        return kind if kind in (_SWAPPED, _REFERRED, _UNKNOWN, _PAID, _LIKED) and before.does == NAME else _OPEN

    def _item(self, index: int) -> Said:
        """What the sentence does with item ``index``."""
        name, lead, after, kind = self.named[index], self.leads[index], self.afters[index], self.kinds[index]
        asked, there = self.asked[index], name.item.id in self.on_bill
        count = lead.count if lead.count is not None else after.count
        count = count if after.recount is None else after.recount
        if after.each:
            us = _HOW_MANY_OF_US.search(self.text) if not after.shared else None
            count = (count or 1) * _number(us.group("n")) if us is not None else 0
            count = count if count <= MOST_OF_ONE else 0
        listed = lead.joint in ("and", "with") or lead.also or _ALSO_AFTER.match(self.gaps[index]) is not None
        ends = _IN_THE_END.search(self.between[index] + lead.said) is not None
        rather = not listed and (
            _RATHER.search(lead.said) is not None and not lead.more or _RATHER_AFTER.match(self.gaps[index]) is not None
        )
        if index and lead.kind == _LISTED and self.leads[index - 1].theirs and " para mi " not in lead.said:
            lead.theirs = True
        # "El té para ella" is the one on the bill, and no second one.
        more = (lead.more or lead.theirs or after.more) and not (lead.definite and there and count is None)
        out = Said(
            name.item.id, NAME, count, more=more, joined=listed,
            only=lead.only or after.only or ends and count is not None,
            single=after.single and not lead.only,
            fixes=(lead.fixes or lead.instead) and not listed or rather, refuses=lead.refuses, affirmed=lead.affirmed,
            # "No, con leche": the other coffee makes way for it.
            instead=(lead.instead or ends or lead.prefers and lead.only or lead.part and lead.fixes) and not listed,
            theirs=lead.theirs or after.theirs, part=lead.part, rest=lead.rest, rather=rather,
            the=lead.definite and count is None, several=count is None and is_plural(name.name, name.item),
            detailed=not after.ends or after.described or _FOR_ONE_OF_US.search(f"{lead.said}{self.gaps[index]}") is not None,
            goes_on=not after.ends,
            listed=kind == _OPEN and count is None and listed and not (self.polite or lead.affirmed or lead.yes),
            also=not index and lead.joint != "with" and listed,
            wrong=lead.wrong and not index and not listed,
            sorry=lead.sorry and not index and not listed and (kind == _OPEN and not self.polite or "lo siento" in lead.said),
        )
        taste = kind == _LIKED or index > 0 and self.afters[index - 1].taste
        how_many = lead.some or count == 0 or out.several and not lead.definite
        if after.kind == NOT_SOLD:
            out.unclear, out.other = NOT_SOLD if kind in (_ASKED, _OPEN) else "", True
        elif after.kind == DROP:
            out.does = NAME if kind == NO else DROP
        elif after.kind == NO and taste:
            pass  # "la tarta me gusta, el zumo no"
        elif after.kind == NO:
            # "Quita el zumo, la napolitana no": not that one.
            spared = kind == DROP or any(entry.does == DROP for entry in self.said)
            if not spared and not asked:
                out.does = NO
                # "Tengo un cortado y una magdalena no" may have lost its question mark.
                unsure = count is not None and (after.paused or lead.joint == "and" and not lead.definite)
                out.plain = not (out.more or after.described or unsure)
        elif after.kind == YES and kind in (_OPEN, _ASKED, _UNKNOWN, KEEP) and not asked:
            out.does = WANT
        elif after.kind == KEEP and kind in (_OPEN, _ASKED):
            out.does = KEEP
        elif after.kind in (NAME, WHAT) and (
            kind == _OPEN or kind == _ASKED and not lead.request and not (after.price and self._headed_by(index) == _ASKED)
        ):
            pass  # something is said of it, or asked: "un cruasán, ¿cuánto cuesta?", and not "quiero un cruasán, ¿cuánto cuesta?"
        elif kind == NO and lead.apart and there:
            out.does = KEEP
        elif kind == NO:
            out.does = NO
            out.plain = after.ends and not (asked or out.more or after.described or lead.some) and (
                count is None or lead.definite or lead.mistaken or self._against(index)
            )
        elif kind == DROP:
            out.does = NAME if lead.prefers and lead.more else DROP  # "en vez de otro té" leaves the first
        elif kind == _SPARED:
            out.does = KEEP
        elif kind == _LIKED:
            out.does = WANT if (self.polite and count and after.ends or lead.part) and not asked else NAME
        elif kind == _MISSED:
            out.does = KEEP if there or asked else WANT
        elif kind == _PAID:
            out.does = WANT if lead.charges and count and not lead.definite and (lead.more or not there) else KEEP
        elif kind == _COUNTED and not there and _MAKE_IT.search(lead.said) and not asked:
            out.does, out.fixes, out.rather = WANT, True, True  # "make it a tea"
        elif kind == _COUNTED:
            out.does = WANT if there and not asked else KEEP
        elif kind == _FOR_THAT:
            out.does, out.more = WANT, True
        elif kind == _ASKED:
            if asked and count is None and not lead.request:
                pass  # "¿quiero la tarta?" asks for nothing
            elif how_many:
                out.unclear = HOW_MANY
            else:
                out.does = WANT
        elif kind == _OPEN:
            if asked and count is None or asked and not self.polite and after.kind != WANT:
                pass
            elif how_many:
                out.unclear = HOW_MANY
            else:
                sure = count is not None or self.bare or lead.affirmed or lead.part or after.kind == WANT
                out.does = WANT if sure else KEEP
        if out.does == WANT:
            out.if_none = self._if_none(index)
        but_not = _BUT_NOT.match(self.gaps[index]) is not None and (count is None or lead.wishes)
        if out.does == WANT and (but_not or _BUT_NEVER.match(self.gaps[index]) is not None):
            out.does, out.unwanted = NAME, True  # "I'd love the cake, but I'm stuffed"
        if out.does == WANT and _ANOTHER_TIME_AFTER.search(re.split(r"[,;:….!?¿—]", self.gaps[index])[0] + " "):
            out.does = NAME
        return out

    def _if_none(self, index: int) -> str:
        """What there has to be none of for item ``index`` to be wanted: "y si no hay, un té", "si no hay zumo, un té"."""
        found = _IF_NONE.search(self.leads[index].said)
        if found is not None and _NO_BOTHER.match(self.leads[index].said[found.end():]) is not None:
            return ""  # "si no hay problema, un té"
        if found is not None:
            return INSTEAD_OF_IT if self.leads[index].said[found.end():].strip() else ""
        found = _IF_NONE.search(self.leads[index - 1].said) if index else None
        missing = found is not None and not self.leads[index - 1].said[found.end():].strip()
        return self.named[index - 1].item.id if missing else ""

    def _headed_by(self, index: int) -> str:
        """What the words before the first item of its list make of that one."""
        while index and self.leads[index].kind == _LISTED:
            index -= 1
        return self.kinds[index]

    def _against(self, index: int) -> bool:
        """Whether item ``index`` is what the one before it is not: "un cortado, no un café con leche"."""
        return (
            index > 0 and self.leads[index].joint == ","
            and self.said[index - 1].does in (WANT, KEEP)
            and self.said[index - 1].item not in self.on_bill
            and self.named[index].item.id in self.on_bill
        )

    def _settle(self) -> None:
        """What two items make of each other: alternatives, one for another, a cancel for the whole list."""
        said, leads = self.said, self.leads
        for index in range(1, len(said)):
            lead, entry, before = leads[index], said[index], said[index - 1]
            if lead.kind == _LISTED and lead.joint == "or" and (before.does in (WANT, KEEP) or before.unclear == WHICH):
                # "Un cruasán o una napolitana": which of them?
                for either in (before, entry):
                    either.does, either.unclear = NAME, WHICH
            if lead.kind == _REFERRED and self.kinds[index - 1] == _SWAPPED and re.fullmatch(_SWAP_FOR, lead.refers):
                # "Cámbiame el zumo (y la napolitana) por un té."
                for at in range(index - 1, -1, -1):
                    if self.kinds[at] != _SWAPPED:
                        break
                    said[at].does = DROP
                entry.does, entry.more = WANT, True
            if (
                lead.kind == _REFERRED and lead.refers in ("que", "a", "than", "to") and leads[index - 1].prefers
                and before.does == WANT and entry.item in self.on_bill and before.item != entry.item
            ):
                entry.does, before.more = DROP, True  # "mejor un té que el zumo"
            if entry.does == NO and entry.plain and before.does == KEEP and self._against(index):
                before.does = WANT  # "era un cortado, no un café con leche"
            if (
                before.does == NO and leads[index - 1].mistaken and entry.does == KEEP and entry.count
                and entry.item not in self.on_bill
            ):
                entry.does = WANT  # "no era un zumo, era un té"
            if lead.kind == _FOR_THAT:
                before.does = DROP  # "el zumo, cámbiamelo por un té"
            there = self.kinds[index - 1] == _OPEN and leads[index - 1].definite and before.item in self.on_bill
            there = there and before.does in (KEEP, NAME, WANT) and (before.count or 1) <= self.on_bill[before.item]
            if there and before.item != entry.item and not self.afters[index - 1].closed and (
                # "El cortado, mejor que sea un té"; "el zumo por un té, ¿puede ser?"
                lead.fixes and lead.prefers and entry.does == WANT and lead.joint != "and"
                or lead.kind == _REFERRED and lead.refers in ("por", "for") and entry.count
            ):
                before.does, entry.does, entry.more = DROP, WANT, True
            alike = (lead.count is not None) == (leads[index - 1].count is not None)
            costs = _THEY_COST.search(self.gaps[index]) or alike and _IT_COSTS.search(self.gaps[index])
            asked = self.afters[index].kind == WHAT and costs and self._headed_by(index) == _OPEN
            if lead.kind == _LISTED and lead.joint in ("and", "with") and (_THEY_ARE.search(self.gaps[index]) or asked):
                # "Un cortado y un café con leche no son lo mismo", "un zumo y una tostada cuánto cuestan"
                for at in range(index, -1, -1):
                    said[at].does, said[at].unclear = NAME, ""
                    if leads[at].kind != _LISTED:
                        break
        for index, lead in enumerate(leads):
            if lead.kind == DROP and lead.prefers and said[index].does == DROP:
                self._in_its_place(index)
            if self.afters[index].kind == DROP and self.afters[index].many:
                # "El cortado y la magdalena, quítalos."
                for at in range(index, 0, -1):
                    if leads[at].kind != _LISTED:
                        break
                    said[at - 1].does = DROP


    def _in_its_place(self, index: int) -> None:
        """"Un té en vez del zumo", "en vez del zumo, un té": the zumo goes only for what is wanted in its place."""
        said = self.said
        so_many = _INSTEAD_SO_MANY.match(self.text[self.named[index].end:])
        if so_many is not None:
            # "En vez de dos cruasanes, uno."
            said[index].does, said[index].count, said[index].only = WANT, _number(so_many.group("n")), True
            return
        opens = index == 0 or re.search(r"[,;:….—]|(?<![a-z'])(?:pero|but) $", self.between[index]) is not None
        for at in (index + 1, index - 1) if opens else (index - 1, index + 1):
            if 0 <= at < len(said) and said[at].does == WANT:
                said[at].more = True
                return
        said[index].does, said[index].place = NAME, True


def _questioned(text: str, named: Sequence[Named], question: bool) -> List[bool]:
    """Which of the items the sentence asks about, going by its question marks.

    "Un café con leche, ¿tienen wifi?" asks nothing about the coffee, and
    "un cortado, ¿vale?" only asks for a nod.
    """
    if not question:
        return [False] * len(named)
    opening = text.find("¿")
    if opening >= 0:
        closing = text.find("?", opening)
        return [opening < name.start and (closing < 0 or name.start < closing) for name in named]
    tail = text[named[-1].end:]
    if re.search(r" , (?:vale|ok|okay|si|verdad|please|por favor|puede ser|right|yes) \? $", tail):
        return [False] * len(named)
    comma = tail.find(" , ")
    if comma >= 0 and _leave_out(tail[comma:].replace("?", " ")):
        return [False] * len(named)  # the question is about something else
    return [True] * len(named)


# ---------------------------------------------------------------------------
# What is said without a name
# ---------------------------------------------------------------------------


def loose(text: str, within: bool = False) -> List[Heard]:
    """What ``text``, which names no item, says all the same.

    ``within``: it is what is left of a sentence that names items, so a "yes"
    or a word of thanks in it answers nothing.
    """
    if not text.strip(" ,.!…"):
        return []
    for pattern, number in _LIKE_A_NUMBER:
        text = pattern.sub(number, text)
    for pattern, rest in ((_CLEARS_REST, True), (_CLEARS, False)):
        found = pattern.search(text)
        if found is not None:
            return [] if _NOT_BEFORE.search(text[: found.start()]) else [Loose(CLEAR, rest=rest)]
    found = _TAKES_BACK.search(text)
    if found is not None:
        if _NOT_BEFORE.search(text[: found.start()]):
            return []  # "no canceles eso"
        return [Loose(BACK, one=_ONE_THING.search(found.group(0)) is not None)]
    if _WAITS.search(text):
        return [Loose(WAIT)]
    if _WHAT_IS_IT.search(text):
        return [Loose(WHAT)]
    placed = _place_or_both(text) if not within else []
    if placed:
        return placed
    if within and _YES_AFTER_ALL.search(text):
        return [Loose(YES, after_all=True)]
    at = _through(_OPENS, text)
    opening, rest = text[:at], text[at:]
    later = _LESS_LATER.search(rest) if within else None
    if later is not None:
        rest = rest[later.end():]  # "con una me vale, quita la otra"
    refusing = _REFUSING.search(opening) is not None
    no = _SAID_NO.search(opening) is not None
    yes = not no and _SAID_YES.search(opening) is not None
    only = _SAID_ONLY.search(opening + rest) is not None
    if _BIG_ONLY.match(rest) is not None:
        return [Loose(TAKE, 0)] if not refusing and not within else []
    for does, pattern in _LOOSE:
        found = pattern.match(rest)
        if found is None:
            continue
        groups = found.groupdict()
        number = groups.get("n") or groups.get("n2")
        count = _number(number) if number else None
        if count == 0:
            return [Loose(TAKE, 0)] if does in (SET, TAKE) and not refusing and not within else []
        if groups.get("enough") is not None:
            return [Loose(SET, count, enough=True, refuses=no, affirmed=yes)]
        if does == SET:
            instead_of = groups.get("not")
            if instead_of and not refusing:
                continue  # "uno, dos": only after "no" is the first one put right
            if not instead_of and (refusing or not groups["be"] and not groups.get("was") and not _CORRECTS.search(opening)):
                continue
            was = groups.get("was") or instead_of
            if not (no or was or groups["be"]) and _SOME_OF_THEM.search(rest) and not _FIXES.search(opening):
                return [Loose(TAKE, count, whose=True, only=True, affirmed=yes)]  # "dos cruasanes, solo uno para llevar"
            return [Loose(SET, count, was=_number(was) if was else None, refuses=no, affirmed=yes, only=only)]
        if refusing and groups.get("asks") and count is None and _YES_NOT.search(opening):
            return [Loose(BACK, one=True)]  # "¿Te quito el cruasán?" "Sí, no lo quiero."
        if refusing or groups.get("bare") and within:
            return []
        if does == TAKE:
            whose = groups.get("whose") is not None
            also = re.search(r" (?:tambien|too|also|igual)(?= )", opening + rest) is not None
            also = also or whose and opening.endswith((" y", " and"))
            asks = groups.get("asks") is not None
            return [Loose(TAKE, count, also=also, whose=whose, asks=asks, refuses=no, affirmed=yes, only=only)]
        if groups.get("bare"):
            return [Loose(MORE, many=True, bare=True)]
        many = groups.get("same") is not None
        out: List[Heard] = [Loose(does, count if many else count or 1, many=many, also=groups.get("too") is not None)]
        return [Loose(YES, firm=True), *out] if does == MORE and _YES_AND.search(opening) else out
    return [] if within else _answer(text)


#: What may stand around a word that says how something is to come: "el de chocolate, por favor".
_AROUND_HOW = _word_of(
    rf"(?P<n>{_NUM})|{_PLEASE}|{_THANKS}|{_ASIDE}|{_WEAK_YES}|si|el|la|los|las|the|one|mejor|prefiero|quiero|quisiera|me gusta"
    r"|i'd (?:like|prefer)|con|sin|de|with|without|of|muy|bien|un poco de|[,.!…¡]"
)


def says_how(text: str, how: Collection[str]) -> Optional[int]:
    """How many of it, where ``text`` (``flat``) says one of the ways ``how`` that something was offered in.

    "Con chocolate, por favor.", "el de vainilla", "dos sin leche". ``0``
    where it says no number, and None where it says anything else besides.
    """
    at, count, found = 0, 0, False
    while text[at:].strip():
        word = _AROUND_HOW.match(text, at)
        if word is not None:
            at, count = word.end(), (_number(word.group("n")) or 0) if word.group("n") else count
            continue
        way = re.compile(r" ([a-z']+)(?= )").match(text, at)
        if way is None or way.group(1) not in how:
            return None
        at, found = way.end(), True
    return count if found else None


def agrees_but(text: str) -> bool:
    """Whether ``text`` (``flat``) says yes to all but what it goes on to name."""
    return _YES_BUT.search(text) is not None


def agrees_with(text: str) -> bool:
    """Whether the sentence ``text`` (``flat``) is a yes, with something else besides: "sí, pero con un café solo"."""
    return _YES_BUT_WITH.search(text) is not None


def without_a_yes_between(text: str) -> str:
    """``text`` (``flat``) with "el café, sí, pero solo" as "el café, pero solo"."""
    return _YES_BETWEEN.sub(" , ", text)


def _place_or_both(text: str) -> List[Heard]:
    """"En su lugar" or "los dos", where ``text`` says no more than that."""
    for pattern, swaps in ((_IN_ITS_PLACE, True), (_AS_WELL, False)):
        found = pattern.match(text)
        if found is not None:
            both = found.groupdict().get("both") is not None
            return [Loose(YES, firm=True, swaps=swaps, also=not swaps, many=both, refuses=text.startswith(" no "))]
    return []


_ACCEPTS_FIRST = re.compile(rf"(?<![a-z']){_ACCEPTS}(?![a-z'])")


def _answer(text: str) -> List[Heard]:
    """A plain yes or no, where the whole sentence is one."""
    said = " " + " ".join(_WHY_NOT.sub(" si ", text).split()) + " "
    if _DECLINED.search(said):
        return [Loose(DECLINE)]
    if len(said.split()) > 16 or _NOT_NOW.search(said):
        return []
    at, firm, weak, count, how = 0, False, False, None, False
    while said[at:].strip():
        goes_on = _YES_GOES_ON.match(said, at) if firm or weak else None
        if goes_on is not None and (firm or goes_on.group("and") and _ACCEPTS_FIRST.search(said[:at])):
            at = goes_on.end()  # "sí, y la cuenta", "vale, y la cuenta"
            continue
        found = _YES_WORD.match(said, at) if not _ENOUGH.match(said[at + 1:]) else None
        if found is None:
            if (firm or weak or count) and _AND_HOW.match(said[at:]) and not _ENOUGH.search(_NOT_SO.sub(" ", said[at:])):
                how = True
                break
            return []
        at = found.end()
        firm, weak = firm or found.group("firm") is not None, weak or found.group("weak") is not None
        if found.group("n"):
            count = 0 if found.group("or") else _number(found.group("n"))  # "sí, uno o dos"
    if count is not None:
        return [Loose(TAKE, count, how=how)]
    if not firm and not weak:
        return []
    return [Loose(YES, firm=firm, after_all=_YES_AFTER_ALL.search(text) is not None)]
