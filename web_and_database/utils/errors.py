'''
what users see when something breaks on our side
the real error goes to the log only
'''

import logging

logger = logging.getLogger(__name__)

UNEXPECTED_ERROR_MESSAGE = 'Something went wrong. Please try again in a few minutes.'


def unexpected_error():
    """Log the exception being handled and return the message to show instead."""
    logger.exception("Unexpected error")
    return UNEXPECTED_ERROR_MESSAGE
