from kitebase.i18n import register_translations

register_translations('it', {
    'The token is missing, expired or not of this gateway':
        'Il token manca, è scaduto o non è di questo gateway',
    'The body is not JSON': 'Il corpo non è JSON',
    'The body must be a JSON object': 'Il corpo deve essere un oggetto JSON',
    "The parameter '{name}' is missing": "Manca il parametro '{name}'",
    "The parameter '{name}' must be a plain value": "Il parametro '{name}' deve essere un valore semplice",
    "No route '{path}'": "Nessuna rotta '{path}'",
    "'{path}' does not answer to {method}": "'{path}' non risponde a {method}",
    'Not found': 'Non trovato',
    'Not done': 'Non eseguito',
    'The operation failed ({id})': "L'operazione non è riuscita ({id})",
    'The request could not be answered': 'Non è stato possibile rispondere alla richiesta',
    'The key is missing or not valid': 'La chiave manca o non è valida',
    'The signature is missing or not valid': 'La firma manca o non è valida',
    'A value of the request is not valid': 'Un valore della richiesta non è valido',
    '{service}: the key of the service is missing or not valid':
        '{service}: la chiave del servizio manca o non è valida',
    '{service} answered with too much data': '{service} ha risposto con troppi dati',
    '{service} answered something that is not JSON': '{service} ha risposto con qualcosa che non è JSON',
    '{service} has nothing for this request': '{service} non ha niente per questa richiesta',
    '{service} has had too many requests: try again later':
        '{service} ha ricevuto troppe richieste: riprovare più tardi',
    '{service} does not accept the key of this application':
        "{service} non accetta la chiave di questa applicazione",
    '{service} did not answer within {n} seconds': '{service} non ha risposto entro {n} secondi',
    '{service} is not reachable now': '{service} non è raggiungibile in questo momento',
    '{service} did not accept the request ({said})': '{service} non ha accettato la richiesta ({said})',
    '{service} answered in a form that is not the expected one':
        '{service} ha risposto in una forma diversa da quella attesa',
})
