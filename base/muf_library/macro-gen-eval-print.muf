( gen-eval-print version 1.0 by Lynx, last revised on February 24, 1991 )
(                                                                       )
( This is called by gen-desc to parse a description and print it out to )
( the user.  For more information, list program #6800.                  )
(                                                                       )
: gen-eval-print #38 ;
(
  Handle _desc_proploc and _proploc
)
: get_prop ( d s -- s )
    
    over "_desc_proploc" getpropstr
    dup 
    number?
    if
        atoi dbref over getpropstr
        dup
        if
            swap pop
            swap pop
            exit
        else
            pop
        then
    else
        pop
    then
    over "_proploc" getpropstr
    dup 
    number?
    if
        atoi dbref over getpropstr
        dup
        if
            swap pop
            swap pop
            exit
        else
            pop
        then
    else
        pop
    then
    
    getpropstr
;
( ... )
: find-token ( s s[token] -- s[left] s[right] name )
    over swap rinstr dup if                                       ( s i )
        1 - strcut                          ( s[left] s[token]+s[right] )
        dup "[" instr strcut swap pop       ( s[left] name+"]"+s[right] )
        dup "]" instr dup if
            1 - strcut                      ( s[left] name "]" s[right] )
            1 strcut swap pop swap              ( s[left] s[right] name )
        else
            pop "" swap                               ( s[left] "" name )
        then
    else
        pop "" ""                                       ( s[left] "" "" )
    then
;
: eval-list-iter
    over over intostr strcat trigger @ swap get_prop dup if
        gen-eval-print call
        1 + eval-list-iter
    else
        pop
    then
;
: eval-list
    1 eval-list-iter
    pop pop
;
: list-select-iter ( s i -- s' s i' or s' ... s' i' )
    over over intostr strcat trigger @ swap get_prop dup if
        rot rot 1 + list-select-iter
    else
        pop
        swap pop  1 -
    then
;
: list-delete-iter ( s ... s sn i s' -- s ... s i' s' )
    over if
        rot pop
        swap 1 - swap
        list-delete-iter
    else
        swap pop
    then
;
: rand-list-select
    1 list-select-iter
    random over % 2 + pick
    list-delete-iter
;
: time-list-select
    1 list-select-iter
    dup 86400 time 60 * + 60 * + - * 86400 / 2 + pick
    list-delete-iter
;
: eval-print ( s -- )
    dup if
        "%sub[" find-token dup if
            trigger @ swap get_prop
            swap strcat strcat eval-print
        else
            pop strcat
            "%list[" find-token dup if
                rot eval-print
                eval-list
                eval-print
            else
                pop strcat
                "%rand[" find-token dup if
                    rand-list-select
                    swap strcat strcat eval-print
                else
                    pop strcat
                    "%time[" find-token dup if
                        time-list-select
                        swap strcat strcat eval-print
                    else
                        pop strcat
                        trigger @ swap pronoun_sub
                        me @ swap notify
                    then
                then
            then
        then
    else
        pop
    then
; 
