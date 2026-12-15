( unparseobj.muf - 1991 Kinomon Firestar                            )
( Version 1.0.0fb - 8-15-91  [from 1.0.0 - 7-15-91]                 )
( A PRISM MUF Group macro.                                          )
(                                                                   )
( Parameters: [ d -- s ]                                            )
(                                                                   )
( Create a standard name for the object, including the # and flags  )
( if the user could normaly see it. Supports all the flags that MUF )
( can see.                                                          )
( Also understands the special cases for *HOME* and <garbage>.      )
var ob
: fb-unparseobj
    ( save curent obj value )
    ob @ swap
    ob !
    ( special case for home )
    ob @ #-3 dbcmp if "*HOME*"    swap ob ! exit then
    
    ( special case for garbage? )
    ob @ ok? not   if "<garbage>" swap ob ! exit then
    
    ()
    ob @ name 
    
    (Is the object LJA or are we a W)
    ob @    "L" flag?
    ob @    "J" flag?
    ob @    "A" flag?
    ob @    owner me @ dbcmp
    me @    "W" flag?
    or or or or not
    if swap ob ! exit then
    
    ( Display the number and flags )
    pop ob @ unparseobj
    
    ( restore the value of ob )
    swap ob !
;
