( Copyright 1991, 1992 Peter Torkelson
  SPDX-License-Identifier: MIT

  Permission is hereby granted, free of charge, to any person obtaining a copy
  of this software and associated documentation files, the "Software", to deal
  in the Software without restriction, including without limitation the rights
  to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
  copies of the Software, and to permit persons to whom the Software is
  furnished to do so, subject to the following conditions:

  The above copyright notice and this permission notice shall be included in all
  copies or substantial portions of the Software.

  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
  IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
  FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
  AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
  LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
  OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
  SOFTWARE.
)

( gen-help.muf - 1991, 92 WhiteFire                                 )
( Version 1.1.0 - 10-1-92 by WhiteFire   - FB update                )
( Version 1.0.0 - 10-17-91 by WhiteFire                             )
(                                                                   )
( Parameters: lib-help [ d s -- ]                                   )
(                                                                   )
( This function is desiged to provide a help system to just tie into)
( your program. You pass it the subject or a "" and the dbref of    )
( where to find the help, and it will look up that subject, and     )
( print it with a defined header and footer. All the text is stored )
( in property lists, they are:                                      )
(                                                                   )
( _help_default:<subject>       Subject to print out if a "" is     )
(                               given as the subject.               )
( _help_subject<n>:<subject>    A list of subjects, one per line.   )
( _help_header<n>:<text>        The text of the header.             )
( _help_footer<n>:<text>        The text of the footer.             )
( _help_txt_<subject><n>:<text> The text for each of the subjects.  )
lvar    subject
lvar    hobj
: hgetprop  hobj @ swap getpropstr ;
: tell-me   me @ swap notify ;
: show-list-loop ( s i -- ) 
    over over intostr strcat hgetprop
    dup
    if
        subject @ "%subject" subst
        command @ "%command" subst
        
        tell-me
        1 +
        show-list-loop
    else
        pop pop pop
    then
;
: show-list ( d s -- ) 
    1 show-list-loop
;
: show-help ( -- ) 
    "_help_header"                  show-list
    "_help_txt_"   subject @ strcat show-list
    "_help_footer"                  show-list
;
: find-help ( s -- s ) 
    1
    begin
        "_help_subject" over intostr strcat hgetprop
        dup
        if
            3 pick                      ( s i sx s )
            strlen                      ( s i sx i )
            over                        ( s i sx i sx )
            swap strcut pop             ( s i sx ~sx )
            4 pick                      ( s i sx ~sx s )
            stringcmp 0 =               ( s i sx i )
            if
                ( Found it )            ( s i sx )
                -3 rotate pop pop
                exit
            else
                ( Another? )
                pop
                1 +
            then
        else
            ( out of subjects and out of luck!)
            pop pop
            ""
            exit
        then
    repeat
;
: lib-help ( d s -- )
    
    swap hobj !
    ( get default subject.. )
    dup not
    if
        pop
        "_help_default" hgetprop
    then
    
    ( Check to see if its a valid help topic.. )
    dup find-help
    dup not 
    if
        pop
        " is not a valid topic." strcat tell-me
        pop
        exit
    else
        swap pop
    then
    
    subject !
    
    show-help
;
PUBLIC lib-help
: main
    trig swap lib-help
;
