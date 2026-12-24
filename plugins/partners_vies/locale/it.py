from kitebase.i18n import register_translations

register_translations('it', {
    'Name and address from the VAT number': 'Nome e indirizzo dalla partita IVA',
    'Write the VAT number first': 'Scrivere prima la partita IVA',
    'Write the country before the VAT number, as in IT01234567890':
        'Scrivere il paese prima della partita IVA, come in IT01234567890',
    'The register of {country} does not answer now: try again later':
        'Il registro del paese {country} non risponde in questo momento: riprovare più tardi',
    'VIES does not have {number}. It may be mistyped, or belong to someone '
    'who does not trade with other countries of the Union':
        "{number} non è nel VIES. Può essere scritta male, o di chi non opera con altri paesi dell'Unione",
    '{number} is valid, but its country does not give the name and the address':
        '{number} è valida, ma il suo paese non comunica nome e indirizzo',
    'VIES has: {found}. Replace what the form has now ({lost})?':
        'Nel VIES risulta: {found}. Sostituire ciò che la form ha adesso ({lost})?',
    'Replace': 'Sostituisci', 'Leave as it is': 'Lascia così',
})
