/* $Header: /home/foxen/CR/FB/include/RCS/strings.h,v 1.1 1996/06/17 17:29:45 foxen Exp foxen $ */

/*
 * String manipulation functions for the MUCK server.
 *
 * Note: code once from BSD sources has been entirely removed. See copyright.c for details on remaining code.
 */

const char* name_mangle();
const char* unmangle();
const char* strencrypt(const char*, const char*);
const char* strdecrypt(const char*, const char*);
