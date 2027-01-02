"""The words a site says by itself, in the language of the page: the arrows of a list, the
button of the menu, what is wrong in a form.

The English is the key. A language that is not here, or a word a site likes better, is in
`words:` of its site.yaml, `{Next: Avanti}`; what nobody translates stays English. The
texts of the pages are the site's and never pass from here.
"""
from typing import Any, Dict, Optional, Tuple

LANGS = ('it', 'de', 'fr', 'es')
# A language as who reads it calls it
LANGUAGES = {'en': 'English', 'it': 'Italiano', 'de': 'Deutsch', 'fr': 'Français', 'es': 'Español'}
_WORDS: Dict[str, Tuple[str, ...]] = {
    'Menu': ('Menu', 'Menü', 'Menu', 'Menú'),
    'Close': ('Chiudi', 'Schließen', 'Fermer', 'Cerrar'),
    'Log in': ('Accedi', 'Anmelden', 'Se connecter', 'Iniciar sesión'),
    'Log out': ('Esci', 'Abmelden', 'Se déconnecter', 'Cerrar sesión'),
    'Username': ('Nome utente', 'Benutzername', "Nom d'utilisateur", 'Usuario'),
    'Password': ('Password', 'Passwort', 'Mot de passe', 'Contraseña'),
    'The username or the password is not right.': (
        'Il nome utente o la password non sono giusti.', 'Benutzername oder Passwort ist falsch.',
        "Le nom d'utilisateur ou le mot de passe est incorrect.", 'El usuario o la contraseña no son correctos.'),
    'This site has no login.': (
        'Questo sito non ha un accesso.', 'Diese Website hat keine Anmeldung.',
        "Ce site n'a pas de connexion.", 'Este sitio no tiene acceso.'),
    'Previous': ('Precedente', 'Zurück', 'Précédent', 'Anterior'),
    'Next': ('Successiva', 'Weiter', 'Suivant', 'Siguiente'),
    'Pages': ('Pagine', 'Seiten', 'Pages', 'Páginas'),
    'Page {page} of {pages}': (
        'Pagina {page} di {pages}', 'Seite {page} von {pages}', 'Page {page} sur {pages}', 'Página {page} de {pages}'),
    'Learn more': ('Scopri di più', 'Mehr erfahren', 'En savoir plus', 'Más información'),
    'Nothing to show yet.': (
        "Non c'è ancora niente da mostrare.", 'Noch nichts zu sehen.', "Rien à afficher pour l'instant.",
        'Todavía no hay nada que mostrar.'),
    # The forms (forms.py)
    'Send': ('Invia', 'Senden', 'Envoyer', 'Enviar'),
    'Thank you.': ('Grazie.', 'Vielen Dank.', 'Merci.', 'Gracias.'),
    'This form needs JavaScript.': (
        'Questo modulo ha bisogno di JavaScript.', 'Dieses Formular benötigt JavaScript.',
        'Ce formulaire a besoin de JavaScript.', 'Este formulario necesita JavaScript.'),
    'This is needed.': ('Questo serve.', 'Das wird benötigt.', 'Ce champ est nécessaire.', 'Esto es necesario.'),
    'This is not an email address.': (
        'Questo non è un indirizzo email.', 'Das ist keine E-Mail-Adresse.',
        "Ce n'est pas une adresse e-mail.", 'Esto no es una dirección de correo.'),
    'This is not a number.': (
        'Questo non è un numero.', 'Das ist keine Zahl.', "Ce n'est pas un nombre.", 'Esto no es un número.'),
    'This is not a date.': (
        'Questa non è una data.', 'Das ist kein Datum.', "Ce n'est pas une date.", 'Esto no es una fecha.'),
    'This is not one of the choices.': (
        'Questa non è una delle scelte.', 'Das steht nicht zur Auswahl.',
        "Ce n'est pas un des choix.", 'Esto no es una de las opciones.'),
    'This is too long: {max} characters at most.': (
        'È troppo lungo: al massimo {max} caratteri.', 'Das ist zu lang: höchstens {max} Zeichen.',
        "C'est trop long : {max} caractères au plus.", 'Es demasiado largo: {max} caracteres como máximo.'),
    'It could not be sent. Please try again later.': (
        'Non è stato possibile inviarlo. Riprova più tardi.',
        'Es konnte nicht gesendet werden. Bitte später noch einmal versuchen.',
        "L'envoi a échoué. Veuillez réessayer plus tard.", 'No se ha podido enviar. Inténtalo más tarde.'),
    'Sending...': ('Invio in corso...', 'Wird gesendet...', 'Envoi en cours...', 'Enviando...'),
}


def add(words: Dict[str, Tuple[str, str, str, str]]) -> None:
    """The words another plugin says in its widgets, in the languages of LANGS."""
    for text, said in words.items():
        if len(said) != len(LANGS):
            raise ValueError(f"{text!r}: one word for each of {', '.join(LANGS)}")
        _WORDS.setdefault(text, said)


def say(text: str, lang: Any, own: Optional[Dict[str, Any]] = None) -> str:
    """A word of the site in `lang`; `own` are the ones of its site.yaml."""
    if own and own.get(text):
        return str(own[text])
    lang = str(lang or '').lower().replace('_', '-').split('-')[0]
    return _WORDS[text][LANGS.index(lang)] if lang in LANGS and text in _WORDS else text
