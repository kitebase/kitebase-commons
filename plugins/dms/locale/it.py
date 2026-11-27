from kitebase.i18n import register_translations

register_translations('it', {
    # The tables and their columns
    'Container':                'Contenitore',
    'Containers':               'Contenitori',
    'Document':                 'Documento',
    'Documents':                'Documenti',
    'Document tag':             'Tag del documento',
    'Code':                     'Codice',
    'Label':                    'Etichetta',
    'Restricted':               'Riservato',
    'Format':                   'Formato',
    'File':                     'File',
    'Note':                     'Nota',
    'Link':                     'Collegamento',
    'Title':                    'Titolo',
    'Type':                     'Tipo',
    'Path':                     'Percorso',
    'Original name':            'Nome originale',
    'MIME type':                'Tipo MIME',
    'Size':                     'Dimensione',
    'Proposed':                 'Proposto',
    'Changed':                  'Modificato',
    'Tags':                     'Tag',

    # The pages, the commands and the dialogs
    'Document list':            'Elenco dei documenti',
    'Documents manager':        'Gestore dei documenti',
    'Rebuild the document index from the disk': "Ricostruire l'indice dei documenti dal disco",
    'Rebuild the index':        "Ricostruisci l'indice",
    'Upload a file':            'Carica un file',
    'New note':                 'Nuova nota',
    'New link':                 'Nuovo collegamento',
    'New container':            'Nuovo contenitore',
    'Classify':                 'Classifica',
    'Card':                     'Scheda',
    'Envelope':                 'Busta',
    'Content':                  'Contenuto',
    'The envelope on disk':     'La busta sul disco',
    'Text':                     'Testo',
    'Address':                  'Indirizzo',
    'Tags to add':              'Tag da aggiungere',
    'Tags to take away':        'Tag da togliere',

    # What the endpoints answer
    '{title} is in {container}.': '{title} è in {container}.',
    'Classify the document':    'Classifica il documento',
    'Classify {n} documents':   'Classifica {n} documenti',
    '{n} documents classified.': '{n} documenti classificati.',
    '{n} could not be:':        '{n} non è stato possibile:',
    'At most {n} documents at a time': 'Al massimo {n} documenti alla volta',
    'Between 1 and {n} documents at a time': 'Da 1 a {n} documenti alla volta',
    'Tick the documents to classify first': 'Spunta prima i documenti da classificare',
    'No document {id}':         'Nessun documento {id}',
    'No tag {id}':              'Nessun tag {id}',
    'The document changed since it was read: open it again':
        'Il documento è cambiato da quando è stato letto: riaprilo',
    'There is no container you can see: a manager creates one first':
        'Non vedi nessun contenitore: prima un gestore deve crearne uno',
    '{documents} documents in {containers} containers: {added} added, '
    '{updated} changed, {removed} removed.':
        '{documents} documenti in {containers} contenitori: {added} aggiunti, '
        '{updated} modificati, {removed} rimossi.',
    'To look at ({count}):':    'Da guardare ({count}):',
    'and {count} more':         'e altri {count}',
    'tags is not a list':       'tags non è un elenco',
    'not a name':               'non è un nome',
    'This document is not a note': 'Questo documento non è una nota',
    'Container reader':         'Lettore del contenitore',
    'User':                     'Utente',
    'Readers':                  'Lettori',
    'Who sees it':              'Chi lo vede',
    'Decide who sees a container': 'Decidere chi vede un contenitore',
    'Who sees {label}':         'Chi vede {label}',
    '{label} is seen by {names} only.': '{label} è visto solo da {names}.',
    '{label} has no readers: it stays reserved to the roles of the installation.':
        "{label} non ha lettori: resta riservato ai ruoli dell'installazione.",
    '{label} is open to whoever uses the documents.': '{label} è aperto a chi usa i documenti.',
    'No user {names}':          'Nessun utente {names}',
    'The manifest of {code} is not valid: the sysadmin repairs it':
        'Il manifesto di {code} non è valido: lo ripara il sistemista',
    'no user {name}: the container stays reserved': 'nessun utente {name}: il contenitore resta riservato',
})
