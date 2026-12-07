# Generated automatically from Makefile.in by configure.
#!/bin/make -f
# $Header: /home/foxen/CR/FB/src/RCS/Makefile.in,v 1.1 1996/06/12 03:17:02 foxen Exp $

# #######################################################################
#                  Makefile for TinyMUCK 2.2fb5.x
# #######################################################################

# #######################################################################
#			User tunable options
# #######################################################################

#
# Prepend line.  used for compiling with things like nice.
#
# PRE= nice -10

#
# Optimizations
# -O			General optimizations, recomended.
# -O2			Heavier optimizations, use at own risk.
# -g			Generate debugging information, suggested, you can
#			alwase "strip netmuck" if you want the space.
# -Wall -pedantic	Good way to get spammed with warnings from GCC.
#
OPTIM= -O -g

#
# Paths
#

# Right below the src/include directories
ROOT= ..

# Where the include files are
INCLUDE= ${ROOT}/include

# Destination for binaries
DEST=${ROOT}/bin

# #######################################################################
# 		Variables set by the configure script.
# #######################################################################
CC=gcc
DEFS=-DHAVE_CONFIG_H
#LIBR= -lm -lnsl -lssl -lxcrypt
LIBR= -lm -lnsl -lssl -lcrypt -lcrypto

# #######################################################################
#  	   Usualy don't need to change anything past here.
# #######################################################################

#
# Include path, Cflags...
#
#CFLAGS= -m32 -Wall ${OPTIM} ${DEFS} -I${INCLUDE}
# -Wno-implicit-function-declaration - strncasecmp should be included from <strings.h>
#     but the muck has ../include/strings.h as well.  Recent gcc makes the
#     implicit declaration an error.  It'll require a bit of work to untangle
#     the includes.  Just ignore it for now - it'll still link fine.
# -m32 - cross-compile for x86-32 because the muck isn't 64-bit clean yet.
CFLAGS= -Wall ${OPTIM} ${DEFS} -I${INCLUDE} -Wno-error=implicit-function-declaration -m32 -std=gnu17

LDFLAGS= -m32

#
# for saving old copies.
#
MV= -mv -f
RM= -rm -f

#
# Misc stuff for odd targets.
#
SRC_PREFIX=
MKDEPEND= makedepend
MAKE= make
MKTAGS= ctags
# for RCS only
GET= co
CLEAN= rcsclean

##########################################################################
#            You should not have to change anything below here           #
##########################################################################

MISCSRC= Makefile ChangeLog COPYING mkversion.sh

PROTSRC= boolexp.c case.c compile.c compress.c create.c db.c \
	debugger.c disassem.c diskprop.c edit.c events.c game.c hashtab.c \
	help.c inst.c interp.c log.c look.c \
	msgparse.c move.c crt_malloc.c oldcompress.c player.c predicates.c \
	p_connects.c p_db.c p_math.c p_misc.c p_props.c p_stack.c p_strings.c \
	property.c propdirs.c props.c rob.c rwho.c sanity.c set.c signal.c \
	smatch.c speech.c strftime.c stringutil.c timequeue.c timestamp.c \
	tune.c unparse.c utils.c wiz.c stderr_log.c

CSRC= ${PROTSRC} \
	balloc.c \
	match.c \
	mfuns.c mfuns2.c

LSRC= copyright.c
MSRC= olddecomp.c reconst.c interface.c

SRC= ${MISCSRC} ${CSRC} ${LSRC} ${MSRC}


COBJ= balloc.o boolexp.o case.o compile.o compress.o create.o db.o \
	debugger.o disassem.o diskprop.o edit.o events.o game.o hashtab.o \
	help.o inst.o interp.o log.o look.o match.o mfuns.o mfuns2.o \
	msgparse.o move.o crt_malloc.o oldcompress.o player.o predicates.o \
	p_connects.o p_db.o p_math.o p_misc.o p_props.o p_stack.o p_strings.o \
	property.o propdirs.o props.o rob.o rwho.o sanity.o signal.o set.o \
	smatch.o speech.o strftime.o stringutil.o timequeue.o timestamp.o \
	tune.o unparse.o utils.o wiz.o stderr_log.o

LOBJ= copyright.o
MOBJ= olddecomp.o sanity.o reconst.o interface.o resolver.o topwords.o
EOBJ= oldcompress.o diskprop.o property.o propdirs.o props.o stringutil.o \
	unparse.o utils.o predicates.o db.o boolexp.o log.o case.o stderr_log.o

OBJ= ${COBJ} ${ROBJ} ${LOBJ} ${MOBJ}
TARGETS= netmuck resolver olddecompress topwords

.c.o:
	${PRE} ${CC} ${CFLAGS} -c $*.c

all:    ${TARGETS} 

announce.o ckmymal.o compile.o compress.o crt_malloc.o db.o extract.o game.o \
help.o interface.o interp.o log.o olddecomp.o prochelp.o props.o reconst.o \
resolver.o sanity.o stderr_log.o timequeue.o tune.o: ${INCLUDE}/stderr_log.h

netmuck:        ${P} ${COBJ} interface.o ${LOBJ} mkversion.sh
	sh mkversion.sh
	${PRE} ${CC} ${CFLAGS} -c version.c
	${MV} netmuck netmuck~
	${PRE} ${CC} ${LDFLAGS} -o netmuck ${COBJ} interface.o version.o \
	 ${LIBR} ${LOBJ}

resolver:	resolver.o stderr_log.o ${LOBJ}
	${PRE} ${CC} ${LDFLAGS} -o resolver resolver.o stderr_log.o ${LIBR} ${LOBJ}

extract: ${P} extract.o ${EOBJ} ${LOBJ}
	 ${RM} extract
	 ${CC} ${LDFLAGS} -o extract ${EOBJ} extract.o ${LOBJ}

topwords: topwords.o hashtab.o
	${RM} topwords
	${CC} ${LDFLAGS} -o topwords topwords.o hashtab.o

olddecompress: olddecomp.o oldcompress.o stderr_log.o ${LOBJ}
	${RM} olddecompress
	${CC} ${LDFLAGS} -o olddecompress olddecomp.o oldcompress.o stderr_log.o ${LOBJ}

#############################################################
# Funky stuff for debugging and coding work.
#

saber_src:
	#load ${CFLAGS} ${CSRC}

saber_obj: ${CSRC} interface.o
	#load ${OBJ} interface.o

tags: ${CSRC} ${MSRC}
	${MKTAGS} ${CSRC} interface.c ../include/*.h

${SRC}:
	${GET} $@

sources: ${SRC}

names:
	@for i in ${SRC}; do echo ${SRC_PREFIX}$$i; done

depend:
	${MKDEPEND} -- ${CFLAGS} -- ${CSRC} ${MSRC} ${LSRC}
	echo chmod -w Makefile
	chmod -w Makefile

prototype:
	cproto -DNOPROTO -I ../include/ -o ../include/proto.h ${PROTSRC} interface.c version.c

# Reformat source files
.PHONY: fmt format lint

format fmt:
	git ls-files -z ':/*.c' ':/*.h' | xargs -0 -r clang-format-22 -i --style=file
	black .

lint:
	flake8 .

########################################################
# Tests.
#

.PHONY: test test-unit test-e2e test-e2e-asan netmuck-asan

test: test-unit test-e2e-asan

# Unit tests (cmocka; needs libcmocka-dev:i386). Each test binary links one
# source file under test plus test/unit/stubs.c, built with ASan/UBSan.
UNIT_DIR=test/unit
UNIT_CFLAGS= -m32 -std=gnu17 -g -O1 -Wall ${DEFS} -I${INCLUDE} \
	-Wno-error=implicit-function-declaration \
	-fsanitize=address,undefined -fno-sanitize-recover=all \
	-fno-omit-frame-pointer
UNIT_COMMON= ${UNIT_DIR}/stubs.c ${UNIT_DIR}/unit.h $(wildcard ${INCLUDE}/*.h)
UNIT_TESTS= ${UNIT_DIR}/test_stringutil

${UNIT_DIR}/test_stringutil: ${UNIT_DIR}/test_stringutil.c stringutil.c ${UNIT_COMMON}
	${CC} ${UNIT_CFLAGS} -o $@ ${UNIT_DIR}/test_stringutil.c stringutil.c \
		${UNIT_DIR}/stubs.c -lcmocka

test-unit: ${UNIT_TESTS}
	@set -e; for t in ${UNIT_TESTS}; do ./$$t; done

test-e2e: netmuck
	cd test/e2e && python3 -m unittest discover

# e2e with AddressSanitizer. We will build in a separate directory to avoid
# mixing ASan and normal objects.
E2E_ASAN_DIR=test/e2e/build-asan

# Make a copy of the sources into the ASan build directory.
# Preserve timestamps so only modified files get recompiled.
netmuck-asan:
	mkdir -p ${E2E_ASAN_DIR}
	cp -p *.c Makefile mkversion.sh ${E2E_ASAN_DIR}/
	$(MAKE) -C ${E2E_ASAN_DIR} ROOT=$(CURDIR)/.. \
		OPTIM="-O1 -g -fsanitize=address -fno-omit-frame-pointer" \
		LDFLAGS="-m32 -fsanitize=address" netmuck

test-e2e-asan: netmuck-asan
	cd test/e2e && \
		NETMUCK=$(CURDIR)/${E2E_ASAN_DIR}/netmuck \
		python3 -m unittest discover

########################################################
# Cleanup stuff.
#

clean:
	${RM} ${OBJ} core version.o ${LOBJ} ${SOBJ} resolver.o
	${RM} -r ${E2E_ASAN_DIR}
	${RM} ${UNIT_TESTS}

cleaner: clean
	${RM} Makefile config.status ${INCLUDE}/autoconf.h ${TARGETS}
	cp Makefile.cfg Makefile

clobber: cleaner
	${RM} tags *~ *.bak *.orig

nuke:
	${RM} ${OBJ} core version.o
	${RM} ${TARGETS} tags *~ *.bak *.orig
	${RM} Makefile config.status ${INCLUDE}/autoconf.h
	cp Makefile.cfg Makefile
	-${CLEAN} *

install: all
	${MV} ${TARGETS} ${DEST}

# #######################################################################
# #######################################################################

# DO NOT DELETE THIS LINE -- make depend depends on it.
