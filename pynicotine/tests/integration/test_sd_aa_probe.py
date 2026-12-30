# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Temporary: films the screen while the player window opens and closes."""

import base64
import math
import os
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import wave

SLOW = 5
COVER = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAQDAwMDAgQDAwMEBAQFBgoGBgUFBgwICQcKDgwPDg4MDQ0PERYTDxAVEQ0NExoTFRcY"
    "GRkZDxIbHRsYHRYYGRj/2wBDAQQEBAYFBgsGBgsYEA0QGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgY"
    "GBgYGBgYGBj/wAARCAJYAlgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF"
    "BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW"
    "V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi"
    "4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC"
    "AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVm"
    "Z2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq"
    "8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD7EoooryzqCiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAK"
    "KKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKA"
    "CiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiii"
    "gAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAoo"
    "ooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAK"
    "KKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKA"
    "CiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAoorzv4y/FL/hUfgS08Sf2F/bH2i/Sx+z/avs+3dHI+7dsb"
    "P+rxjHfrxVQhKclGO7JlJQXNLY9Eor5K/wCG2/8AqmX/AJWv/uevon4a+O7L4kfDXT/FtlbfZPtIZZbUyeYYJFYqyFsDPTIOBkEH"
    "FbVsJVormmrIzp4inUdoM6yiiiuc2Civl/xL+2PZaL4w1PR9O8C/2na2dy9vHe/2r5QnCsV3hfJbAOOOTxitP4d/tV/8J98TdJ8I"
    "f8IH/Z/9oSMn2r+1PN8vCM+dnkrn7uOo611vA11HncdPVHOsXSb5U9T6NooorkOgKK8r+NXxqsvg9pulSNov9sXmoyuqWouvs+2N"
    "ANzltjd2UAY5yeeK8o0z9tO0u9as7W/+H5srSWdI5roat5nkoWAZ9vkDdgZOMjOOorpp4OtUjzxjp8jCeJpwlyyep9V0UisGUMpB"
    "BGQR3pa5jcKK87+MvxS/4VH4EtPEn9hf2x9ov0sfs/2r7Pt3RyPu3bGz/q8Yx368V4d/w23/ANUy/wDK1/8Ac9dNLB1qseaEbr5G"
    "FTE06b5ZPU+taK+TE/baQuBJ8NGVe5XWMn8vIFeieA/2pPh14y1OHSr/AO1eHb+Zgka3+0wyMeiiUHAP+8Fqp4GvBXcRRxVKTspH"
    "t9FFed/GX4pf8Kj8CWniT+wv7Y+0X6WP2f7V9n27o5H3btjZ/wBXjGO/XiuaEJTkox3ZtKSguaWx6JRXyV/w23/1TL/ytf8A3PR/"
    "w23/ANUy/wDK1/8Ac9df9nYj+X8V/mc/12j/ADfgz61or53+GX7Un/Cxvippfgz/AIQX+zft/m/6X/afneX5cLyfc8lc52Y6jrn2"
    "r6IrnrUJ0XyzVmbU6saivBhRRXz98VP2obL4cfEm58I2nhL+23tYo2nuP7Q+zhJGG7YF8p84Uqc56kjHFFKjOtLlgrsKlWNNXmz6"
    "BorwH4UftPWXxK+I8HhG68J/2JJcwyPbz/2h9o8yRBu2bfKTGVDnOf4cY5r36irRnRlyzVmOnVjUV4MKKKKyLCiivJfjb8bf+FOf"
    "2F/xTP8AbX9q/aP+X37N5XleX/0zfdnzfbGO+aunTlUkoQWpM5xhHmlsetUV8lf8Nt/9Uy/8rX/3PT4v22ojKBP8NXRO5TVwxH4G"
    "Afzrq/s7Efy/iv8AM5/rtH+b8z6yoryX4cftEfD/AOI2ox6RbT3Gk6xJxHY6gAvnH0jcEqx9uCfSvWq5alOVN8s1ZnRCcZq8XcKK"
    "Kz9d1iy8PeGNQ17UX2WlhbyXMzd9qKWOPfipSu7Ipu2poUV8lf8ADbf/AFTL/wArX/3PXvfwk+Jll8Vvh2via2sP7PmW4ktriz87"
    "zvJdcEfPtXOVZW6DrjtXRVwlalHmnGy+RhTxNOo+WL1O6ooormNwor5K/wCG2/8AqmX/AJWv/uevq2C4e50uK6jjUPJEJFRmwMkZ"
    "AJx+uPwrethqlG3tFa5lTrwq35HcsUV8ta5+2DqXhzxJfaDq/wAKmt76ymaCaJta6Mpxx/o/IPUHuCDXtfwn+Jum/Fb4fp4jsrT7"
    "DOkz291YmXzTA45A3YXcCpUg4HXHanUwlWnHnmtPkKGIpzlyxep3VFFeIfGL9o7TPhV4ttvDlt4f/t6+aHz7pRe/ZxbA/cUny3yx"
    "GTjjA2nnNZ0qU6suWCuy6lSNNc0noe30V478GPjdqvxf1LUPL8C/2Pplig8y/bUfPDSt92NV8pcnGSTnjj1FexUVaUqUuWe4QqRm"
    "uaOwUVzPxC8aWXw++G2q+Lr6H7QllEGS3D7DNIxCogbBxliBnBwMnBxXzh/w23/1TL/ytf8A3PWlHCVay5oK6IqYinTdps+taK5v"
    "wD4xsvH3w40nxdYxeRHfw72g37/JkBKum7AztYMM4GcZwK6SsJRcW09zVNNXQUUUUhhRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABR"
    "RRQAUUUUAFFFFABRRRQAV87/ALZX/JCdJ/7D0P8A6T3FfRFfO/7ZX/JCdJ/7D0P/AKT3FdWC/jw9TDFfwpHxRHp1zLoVzqyoTb28"
    "8Vu7Y6PIsjKPyif8q+n/ANjXxp5Gr634BupsJcqNRs1J43rhJQPcrsP/AAA1x3wI8FDx/wDBb4qeH44g975Nhc2XHInj+0sgHpuw"
    "V+jGvLPh94ruPAvxR0XxTDv/ANAuleVF6vEflkT8ULD8a9+uliI1KXVf5XR49JujKFTo/wDhj9RK89+N3jb/AIQH4Ia1rUM3l30s"
    "f2OyIOD50mVBHuo3P/wCu9triC8s4bu1lWWCZBJHIpyHUjII9iDXxn+2J42/tLxzpnga0mzBpUX2q6UHrPIPlB91jwR/10NeBg6P"
    "tayi9up6+Jq+zpuSPnjTdGuNT0rWb+IHy9LtVupTjjDTxQgfnKPyrvf2dv8Ak5vwn/18S/8AoiSu28OeCv7F/YG8a+L7qHbda3Pa"
    "LCSORbxXkSj6ZcyH3AWuJ/Z2/wCTm/Cf/XxL/wCiJK+gnVVSnVt0uvwPIhT5Jwv1s/xP0boorkfih4wj8B/CPXfFBZRNa2xFsD/F"
    "O/yRjHf5mXPsDXy8YuTUV1PelJRTbPh/9pLxp/wmPx81NYJd9jpGNMt8HgmMnzD+MhfnuAK4jxt4M1LwRq2nWOpoyvfaZbaigYYI"
    "EsYJU/7rB1/4DV/4WeFZfH3xq0Lw/OGmjursS3bNyTEmZJST6lVYZ9SK+mP2yPBwvPBWi+NLWEeZp0xsrgqP+WUnKE+yuuP+2lfT"
    "e1jQnToLt/wx4Xs3VhOqz0z9nnxn/wAJr8A9HuZpfMvtOX+zbrJyd0QAUn3KFCT6k16lXxN+x74z/sr4laj4NupcW+swebApP/Le"
    "IE4H1Qvn/cFfbNeFjqPsqzS23PWwtT2lNM+d/wBsr/khOk/9h6H/ANJ7ivnr9nDwV4Z8e/GKXQ/Fmmf2hYLp0s4h86SL51ZADujZ"
    "T0Y8ZxzX0L+2V/yQnSf+w9D/AOk9xXjP7IP/ACcHN/2CJ/8A0OOvSw0nHBSaeupw10nikn5H0PqX7LHwZvrJ4LXw/eabIwwJ7XUJ"
    "mdfcCRnX8xXxl8V/h3d/C/4mXfhe4uvtcIRbi1udu0ywtnaSOxBDKfdTX6Satrui6DYPe63q9jp1ugy0t3OsSgfViK/Pj9oP4haX"
    "8SPjNPq+iFn0yztksLadlKmZUZmL4PIBZ2xnnAHTpUZZWrTm1Jtx8ysdTpRjdKzPrH9mHxnf+MPgPbrqk7z3mk3L6a0znLSIqqyE"
    "nvhXC5/2a539sr/khOk/9h6H/wBJ7itj9lTwpfeGfgKl3qMLQzaxdvqCRuMERFURCR7hNw9mFY/7ZX/JCdJ/7D0P/pPcVzw5frvu"
    "7XN5X+q+92Pmr4FfDnRvih8UZPDWu3d/a2q2MlyJLJ0V9ysgAyysMfMe1fSf/DGnw1/6GDxX/wCBFv8A/Ga+e/2cvG3hnwD8YZdc"
    "8V6ibCwbTpYBKIZJfnZkIGEUnop5xX1j/wANPfBH/ocX/wDBbdf/ABquvHTxKq2pXt5I5sJGi4fvLXKngT9mfwP8PviBp/i/R9Y8"
    "QXF7Y+Z5cd3NC0bb42jOQsSno579cV7RXIeB/if4I+I/2/8A4Q3WTqP2Dy/tObaWHZ5m7Z/rFXOdjdM9K6+vIrzqSl+938z0qUYR"
    "j+72M/XdZsvDvhfUde1F9lpYW0lzKe+1FLHHvxxX5o2MOq/FH40QxTuxv/EGqAyuvPl+bJliPZQSfotfW/7XfjT+w/hLa+FLWXbd"
    "a5PiQA8i3iIZvplzGPcbq8o/Y+8If2t8Vr/xZcRboNFtdsTEf8t5sqMfRBJ+Yr1MCvYYedd79P69TgxT9rWjSX9f0jxTTrzVvh78"
    "UILxVMepaFqPzIePnikwyn2O0g+xr9PNH1Wz1zw9Y61p0nmWl7bpcwv6o6hh+hr4U/as8If8I38d5dXt4ttprkC3ikDgSj5JB9cg"
    "Of8Afr3n9knxn/wkHwal8N3Mu670GcxAE5Jgky8Z/A+Yv0UU8wSrUIV1/X9MWDfsqsqTPf6KKK8Q9QK+Sv22/wDmRf8At/8A/bav"
    "rWvkr9tv/mRf+3//ANtq7cu/3iPz/JnLjf4Mvl+ZxP7L3w38F/EXV/EkPjLRv7SSzht2gH2mWHYWZw3+rdc52jrnpXvXiH9lD4Ta"
    "po8tvounXmhXhU+Vc293LMFbtuSVmBHqBg+4rwX9l74keC/h1q/iSbxlrP8AZqXkNusB+zSzbyrOW/1aNjG4dcda9z8UftZfC7Sd"
    "Fml8O3V3r9/tPkwRWskCFu295VXC/QE+1duL+s+3fsr2072/yOXD+w9kvaWv+P8AmfD+qWGoeGPF17pcspiv9LvHgaSFiCksTlSV"
    "PXgrwa/TT4fazd+IvhP4a16//wCPu+0y3uJjjGXaNSxHsTk/jXwT4C+GHjX41fEKbUvsk0FjeXj3Oo6u8ZWFN7ln2E8M+ScKM9Rn"
    "Aya/RDTNOtNI0Wz0mwi8q0s4Et4Y/wC6iKFUfgAKWa1ItRh9pbjy+DTlLoWq+ef2u/Gn9h/CS18KW0u2612fEgB5FvEQzfTLGMe4"
    "3V9DV+eP7SPjT/hMfj5qggl32Ok40y3weD5ZPmH8ZC/PcAVy5dR9pWTey1OjG1OSm0upxGm+DNS1P4Ya741gRvsekXNtbynHBEu8"
    "E59iIx/wMV7X+x94z/sn4l6h4NupcW+swebApP8Ay3iBbA+qF8/7or2f4S/Cy2P7Hn/CKahEsdx4js5bydmH3HmXMTY9VURH6rXx"
    "Jomqap4G+ItlqscbQ6jo98rtExx88b/Mh9jgqfqa9ZVFi41KXbb+vU8/keHlCf8AX9WP1OoqlpGqWeueH7HWtOk8y0vbdLmF/wC8"
    "jqGU/kRV2vmmraHt7n5K1+r+lf8AIBsf+veP/wBBFflBX6v6V/yAbH/r3j/9BFe5nG0Pn+h5WW7y+R8y/ta/Cn7fpafE7RLbNzaK"
    "sGqog5ki6JN9V+6f9kjsteR/sz/Ej/hBfi9Fpl/cbNH1zbZ3G44WOXP7qT8GJUnsHJ7V993dpbX+nz2N7Ak9tcRtFLFIMq6MMFSO"
    "4IJFfm78ZvhrdfC74pXWigSNpk/+k6dO3O+EnhSf7ynKn6A9xSwFVV6bw9T5f15DxdN0pqtA/QXx54y03wD8PdT8V6oQYrOIskWc"
    "GaQ8JGPdmIHtye1fm1LJ4k+JXxMaQq9/rmt3vCj+KR24A/uqB+AA9BXX/Ez40638R/Anhbw7feYg0u3zeuWz9ruRlFlP/bMA/wC8"
    "79sV7j+yR8KvsenSfE7WrbE9yrQaUjjlI+jzfVuVHsG7MKujTWBoyqT+J/1/wSKk/rVRQjse+fDbwJp3w4+G+n+FtO2uYF33M4GD"
    "cTty8h+p4HoAB2rrKKa7pHE0kjqiKCzMxwAB3NeHKTk3J7s9aMVFWR8nftmeNMR6H4BtZeWzqd4oPblIgf8AyIceymvm248Galb/"
    "AAlsfHrowsbrU5dOGRxlY1dWB9/3g/4Aau/FDxdN8QfjHrfiOPfJFd3RjtEwc+SvyRAD1KhTj1Jr7K8TfCRF/YuPgCGBW1DTtNW7"
    "TaMk3afvn2/7zGRfo1fQKawdOnB7t6/qeM4vEznJdNjgP2NPGfm6drngK6l+aFhqVopP8LYSUD2B8s4/2jX1bX5mfCHxkfAfxn0L"
    "xG8hS1juBDd+nkSfI5PrgHcPdRX6ZAhlDKQQeQR3rz80o8lXmWzO3AVOany9haKKK807QooooAKKKKACiiigAooooAKKKKACiiig"
    "AooooAKKKKACiiigAooooAK+d/2yv+SE6T/2Hof/AEnuK+iK+d/2yv8AkhOk/wDYeh/9J7iurBfx4ephiv4Ujkv2JP8Amev+3D/2"
    "5rx/9ojwR/whHx41WC3h8uw1I/2laYGAFkJ3qPTDhwB6Yr2D9iT/AJnr/tw/9ua6/wDa58Ef298J7bxZaQ7rvQpsyEDk28pCt9cM"
    "Iz7DdXp+29njpJ7Oy/BHD7Lnwia3X+Zpfs6/Ea21D9mVrvWLghvC8ctvdMTk+REnmI30Efy/8ANfGVxLrXxS+MTSAbtT8QalhV6h"
    "DI+AP91QQPYLVjwp4+vvC/gHxh4Ytt/leIbWGAsp+4ySgk/QxtKv4ivXf2P/AAV/bHxMvvGV1DuttFg8uAkcG4lBXI9cIH+m5a39"
    "msL7Wt32/r1Med1+Sn9/9eh7j8fNFsvDn7F+saBpybLSwtrG2iHfal1AoJ9zjJ96+T/2dv8Ak5vwn/18S/8AoiSvsH9pv/k1jxT/"
    "ANun/pZDXx9+zt/yc34T/wCviX/0RJXPgnfCVG/P8jbFK2Igl5fmfo3XyV+2Z4040LwDay+up3ig/VIgf/Ihx/umvrOSRIomlldU"
    "RAWZmOAAOpJr8xvij4wfx58Xdd8UF2MFzclbYH+GBPkjGO3yqCfcmuXK6PPV5nsjfH1OWny9z339jLwh5uqa/wCObiLKwIum2rEc"
    "bmw8pHuAIx/wI19NfEDwtF42+F+ueFpQub+0eOIt0WUfNG34OFP4V8CaNov7QWg6YLHw9pPxL0yzLGQQWEF7DGWPVtqADJwOav8A"
    "/GT3/VW//KhXXiMK6tX2qml2OejiFCnyODPP/Dus6j4M8e6drlujR3ulXiTeW3B3I3zI31wVP1NfqJpOqWet6BY6zp8nmWl7AlzC"
    "/wDeR1DKfyIr8ufEei+KdH1Yt4t0nWLC+uy1wTqsEkUs5LHc/wC8ALZOcn1zX2r+yX4z/wCEh+DD+HbmXdeaDOYACckwSZeM/n5i"
    "/RBTzWlz01VXQMBPlm4PqVP2yv8AkhOk/wDYeh/9J7ivkz4cfDrW/ih4xbw3oF1p9tdrbvcl753SPapUEZRWOfmHavrP9sr/AJIT"
    "pP8A2Hof/Se4rxn9kH/k4Ob/ALBE/wD6HHTwlR08G5x3VxYmKniVF9bHnPxL+Fnij4VeILbSvEotJftUPnQXVk7PDIAcMAWVTuBx"
    "kY7j1FehfsweC/h3408d3Vv4vWW61OzVbmy0+VgLe5UfeLDGXKnB25wQTkEA19Y/GT4aWnxR+GN1ohEcepwZuNOuG48uYDgE/wB1"
    "h8p+ueoFfnjpWp6/4C8fQalaeZYazpF0fkkGDHIhIZGHp1UjuCRWlCu8XQcU7SIq0lh6qdrxP1OVVRAqqFUDAAGABXzx+2V/yQnS"
    "f+w9D/6T3FewfDzxxpfxE+Hen+KtKIVLhNs0GctbzDh4z9D09QQe9eP/ALZX/JCdJ/7D0P8A6T3FePhIuOIjF73PRxDUqLa7HyZ8"
    "OPh1rfxQ8Yt4b0C60+2u1t3uS987pHtUqCMorHPzDtXrP/DGvxP/AOg74S/8Crj/AOMVT/ZB/wCTg5v+wRP/AOhx193V6WOx1WjV"
    "5IbHFhMLTqw5pHh37O3wa8T/AAj/AOEk/wCEkv8ASLr+0/svk/2fLI+3yvN3bt8a4/1i4xnoele40VyHxS8YJ4D+EWu+J96rPbWx"
    "W2B/inf5Ixjv8zAn2BryJzniKl3uz0oxjRhZbI+H/wBpDxp/wmXx91TyJd9jpONMt8Hg+WT5h/GQvz3AFfVn7MfhD/hFv2ftOuZo"
    "tl3rLtqUuRztfAiH08tVb/gRr4EsNP1XXtZSx0yxvNT1C4YlILaJppZTgscKoJY4BJ+hr0uCD9pe1tY7a2h+K8MESCOOKNdQVUUD"
    "AAA4AA4xXv4nDc1KNGMkrHj0K1qjqNXufTH7WnhD+3/gkmvwRbrrQrkT5AyfJkwkgH4+Wx9kNfOv7MfjP/hE/j3YWlxLssdaU6bM"
    "CeA7EGI/XeFX6Oazryz/AGktR0+aw1C1+Kl3azoY5oJ0v5I5FIwVZTwQR2NebzQanoWuGG5gutO1GzlG6OZDFLDIpzypwVIPrTw+"
    "HtRdGUkwrVr1VVSsfq9RXM/DzxZD45+F2ieKoSub61V5VXoko+WRfwdWH4V01fNSi4txfQ9uLUldBXyV+23/AMyL/wBv/wD7bV9a"
    "18lftt/8yL/2/wD/ALbV2Zd/vEfn+TObG/wZfL8zx/4KfBn/AIXDf6xbf8JJ/Yv9mxxPu+x/afM3lhj/AFiYxt9+teo6r+xXrUFi"
    "76J48sb24AysV3YtbKx9Nyu+PyqT9in/AJD3jH/r3tf/AEKSvsCuzG42tSrOMXpp27HNhsLTqUlKS1Pze0/xn8V/gn45l0UarfWF"
    "zp8gSbS7mUzWzjgj5CdpUgjDLg4PBFfefwz8e2HxJ+Gmn+K7GLyGnBjuLbduMEynDpnuM8g9wQa+Nv2s9V0vU/2hni02SOR7LT4b"
    "S6aPkecGdyCfUK6A+mMdq9v/AGOLa6h+CGqTzBlgm1iRoQe4EMSkj2yMfgarHQjUw8azVpaCwsnCs6Sd0es/FHxgngP4Ra74oLqJ"
    "7a2K2wP8U7/JGMd/mYE+wNfnb8PvDM/jv4s6J4bJkkOoXii4fJLeWDulbPqEDGvoz9szxpzofgG1l9dTvFB+qRA/+RDj/dNfOfhD"
    "RfiPNMdd8BaT4pkkgZoTf6HBOTGxUZTzIhwcEZGehrXL6Xs6Dnezl/SM8ZU56qjukfp9FFHDAkMKKkaKFVFGAoHAAr8//wBqDwh/"
    "wi/x/vryCLZZ61Guox4HG9srKPrvVm/4GKpf8ZPf9Vb/APKhXP8AivRfjJf6eNU8c6T46ubSyUkXWtQXTx26sQD88owgJC9xnilg"
    "8L7Cpzc6dx4nEe1hblZ9ZfsleM/+Eg+DMnhy5l3XegzmEAnJMEmXjP4HzF+iivfq/Pv9mLxn/wAIn8e7GzuJdljraHTpQTwHYgxH"
    "67wF+jmv0Erzsxo+zrO2z1OzBVOekvLQ/JWv1f0r/kA2P/XvH/6CK/KCv1f0r/kA2P8A17x/+giu7ONofP8AQ5ct3l8i3XxT+1z8"
    "RNM8QeLrLwPpcUE50V2ku7zALLMwAMSt2AAG71bA/hr6F+O3xUh+F3wzlurWRDruobrfTYjzhsfNKR/dQEH3JUd6+Fvh54M1b4n/"
    "ABUsfD0MsryXkxmvLtvmMcQO6SViepxnGerEDvWWW0Er4ieyNMbVvajHdnMXOn31nbWlxd2ksMV5EZ7d3UgSoHZNy+o3Iw+oNfoj"
    "8BPiFpvj/wCDunyWsUFrfaXGlheWcICrEyKArKvZGUAj05H8Ncp+0J8HbDXPgZa/8Ixp6xXvhaDdZwxjl7ZVAki9ScKGHclcfxGv"
    "lb4KfE24+F3xQttWd3bSbrFtqUC87oifvgf3kPzD8R3NdNS2PoOUfiX9fiYwvhKtpbM/SSvJf2j/ABp/whvwC1TyJdl9quNMtsHk"
    "eYD5h/CMPz2JFeq2t1b3tjDeWc6T288ayxSxnKurDIYHuCCDXxD+1540/tv4s2nhO1l3WuhwfvADwbiUBm+uEEY9jury8DR9rWSe"
    "y1O7F1eSk2upxX7PPhD/AITH9oHRLaWLzLTT3OpXPGRtiwVB9jIY1P1r9GK/Mnwjovxat7X+3PAek+NIoLlTH9u0OC5VZVDcr5kQ"
    "wwDDpnqK6b/jJ7/qrf8A5UK9TG4X28786Vjgwtf2Ubcrdzn/AIx+EP8AhB/jb4g0COLy7Vbkz2oA48mT50A+gbb9VNfcH7PnjP8A"
    "4Tb4CaNdzS+ZfWC/2bdknJ3xABSfcoUY+5NfCfi/RfiiQNe8faT4uIULbi/1yC44HJVPMlH+8QM+tey/seeM/wCy/iNqXgu6lxBr"
    "EHn26k/8t4gSQPrGXJ/3BVY2l7TDJ3u4/wBMWFqcla1rJn2vRRRXzp7IUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABR"
    "RRQAUUUUAFfO/wC2V/yQnSf+w9D/AOk9xX0RRWtCr7Kop2vYzqw9pBx7nyV+xJ/zPX/bh/7c19UaxpVlrvh6+0TUYvNs763e2mT1"
    "R1Kn9DV2iqxFf21V1ErCo0vZwUNz8rPFXh698J+NtV8NagP9J0+5e3c4wH2nAYexGCPYiv0E/Z/8E/8ACD/AfR7KeHy7++X+0bwE"
    "YPmSgEKfdUCKfdTXp9FdGKx8q8FC1jChhFRk5XueS/tN/wDJrHin/t0/9LIa+Pv2dv8Ak5vwn/18S/8AoiSv0bopUMb7KjKly3vf"
    "8VYqrhvaVFUvseR/tI+NP+EO+AeqCCXZfatjTLfB5HmA+YfwjD89iRXxX8G/Cf8Awmvxx8O6FJF5ls10Li5BHBhi/eOD9Qu36sK/"
    "TCinh8b7Cm4Rjq+txVsL7Wak3ougUUUVwHWfN37YvhL+0/hjpfi2CLM2kXXlTMB0hmwMn6OsYH+8a8N/Zg8Z/wDCKfHqysriXZZa"
    "2h06UE8CRjmI/XeAv0c1+gdFd9LHctB0ZRuvU5J4XmqqqnY+d/2yv+SE6T/2Hof/AEnuK8Z/ZB/5ODm/7BE//ocdfd1FKnjOSg6P"
    "Lv1HPDc1VVbhXyL+1r8JvKmX4o6FbfI5WHV44x0bhUn/AB4Rvfae5NfXVFYYevKhNTia1qSqx5WfAX7NnxY/4V98RBour3Ozw/rL"
    "rFOXPy203RJfYc7W9iCfuivdf2yv+SEaT/2Hof8A0nuK+iKK3qYyMqyrKNmvPf8AAxhhnGk6TkflJpOt6zoF+b7QtXv9LuihjM9l"
    "cPA+04yu5SDjgce1bf8Aws/4lf8ARQ/Ff/g2uP8A4uv1AorrebRerp/j/wAAwWXtbT/D/gn5z/DX4i/EG++NHhCyvfHXiW5tp9bs"
    "opYJtTndJEadAyspbBBBIIPWvYv2zPGmW0PwDay9M6neKD9UiB/8iHH+6a+tqK55Y6Lqxqcm3n/wDVYSSpuHNv8A13Pir9jjwn/a"
    "PxH1fxdPFmHSrUW8LEf8tpsjI+iK4P8AvivtWiiubFYh16nO1Y3oUVShyhXwp+1x4S/sP42ReIYItttrlqspIGB50eI3A/4D5R+r"
    "GvuuinhcQ8PPnSuGIoqtDlPlb9jTxn9o0XW/Ad1Ll7ZxqNopPPlthJAPYNsP1c19U0UVGIqqrUc0rXHRpunBRbvYK+Sv22/+ZF/7"
    "f/8A22r61op4at7Goqlr2CtS9rBwva5+X/gn4keNPh1cXk3g3Wf7Ne8VFnP2aKbeFJK/6xGxjcemOtdRe/tB/GzW7VrCTxrfESDb"
    "iytoYJD9GijVh+Br9GKK75ZlTk+Z0lf+vI41gppWVR2/rzPzu+H37P8A8RviHrMc9zpl3o+mSPvn1TU42TIJySithpGPPTjPUivv"
    "Xwt4a0XwL4GsfDukILfTtPh2hpCMnqzO59SSWJ9Sa3KK5MVjJ4j4tEuh00MNGjtufmH8UPGD+PPi5rvigsxhurki2DfwwJ8kYx2+"
    "VVz7k193fs/eE/8AhEP2fdAs5Ytl1exf2jccYO+b5gD7hNi/8Br06itMTjfbU1TjGyXmRQwvs5ubd2wrM8R6Ha+JvB+qeHr4f6Pq"
    "FrJayHGcB1K5HuM5H0rTorhTad0dTV9GflJd22o+HfE89nKWttQ066aNipwY5Y3wce4Za/Tb4e+K4fHHwv0TxVCVzfWqvKq9ElHy"
    "yL+Dhh+FdLRXbi8asSknGzXmcuHw3sW9bpn5K1+qg1Ow0XwOmr6pcpbWVpZCeeaQ4CIqZJP4CtaijGY36zy3ja3n/wAAMNhvY31v"
    "c/M/4t/Ee/8Aif8AEy88Q3G+OyX9xYWzH/UwAnaP948sfcnsBX1t+y58L/8AhDPht/wlOq2+zWddRZQHHzQW3WNPYt98/VQeVr3q"
    "iqr4/wBpSVKEbL1FSwnJP2kndh2r88f2h/hn/wAK5+LU7WFv5eiatuu7HaMLHk/vIh/useB/dZa/Q6iscJinh5cyV0a4igq0bM+S"
    "f2a/jlZaX8P9U8I+LLzH9i2kt/p8jtzJAil3hGerL1UdwSOi18vazqmo+KfGF9rF2Gmv9Tu3ndV5LPIxOAPqcAV+q9FdNPMI05yn"
    "GG/n/wAA554OU4xi5beX/BOc8AeGI/Bnww0LwvGFBsLNIpCvRpMZkb8XLH8a6OiivNlJybbO5JJWRxPxe8J/8Jt8E/EPh5IvMuZb"
    "VpbYAcmaP95GB9WUD6E1+cfhXxDeeE/G+leJbAn7Rp91Hcqucb9rZKn2IyD7Gv1SoruwuN9hBwcbpnLiML7WSknZoqaVqVnrOhWW"
    "r6fKJbS8gS5hcfxI6hlP5EVboorgZ1hRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQA"
    "UUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUU"
    "AFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFF"
    "FABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRUN3eWlhZvd311Da26Y3zTuERcnAyTwOSB+NJu2rHGLk7Lcm"
    "orzbxF8ZvD+k3BttIt31iVWw7xv5UIwSDhyDuOQOg2kHIavMtZ+K/jPWEMS36adEyhWSwTyySDnO8kuD0HDAYHTk582vm2HpaJ3f"
    "l/mfS4DhPMMWlJx5I95afhv99j6Jv9Y0nSvL/tTVLKx83Pl/aZ1i34xnG4jOMj8xXGX/AMZfBNn5f2ee91DfnP2a3K7MY6+Zt657"
    "Z6HpxXztNNNcXElxcSvLLIxd5JGLM7E5JJPUk96ZXlVc8qy/hxS/E+rwvAuFhrXqOT8tF+r/ABPZrz48/wDHwlh4a/vCCWe5/wC+"
    "WZAv0JUN7Z71jf8AC8vFn/QO0X/vzL/8crzKiuKWZ4qW8/yPbpcMZZTVlRT9W3+bOz/4Wv4//wCg/wD+SsH/AMRR/wALX8f/APQf"
    "/wDJWD/4iuMorD65X/5+P72dv9j4D/nxD/wGP+R2f/C1/H//AEH/APyVg/8AiK1ofjf4vit443tNJmZVCmWSFwzkDqdrgZPXgAe1"
    "ebUVUcdiI7Tf3mdTI8vqaOhH5JL8j2C0+PN2lmi33hqGa4Gd8kFyYkPPGFKsRxjuf6V1Nj8aPBl3cNHcHULBQu4S3MGVJyOP3ZY5"
    "5z0xx1r52orpp5viYbu/qjzcRwfllX4YOL8m/wBbr8D650vxFoOt7RpOsWV27RiXyopQZFXjlk+8vUA5AwTg1p18Z12GjfE/xnoz"
    "jbqz30W4u0N/++DEjH3j84A4OAwGfqc+jRz2L0qxt6HzmN4EqR1wtW/lLT8V/kj6corynw/8b9Ku3S38RWD6c20A3MJMsZbB3EqB"
    "uUZAwBu68njNemWOpadqlu1xpl/a3sStsMltKsihsA4ypPOCOPevYoYqlXV6crnx+OyrF4GVsRTa891960LVFFFdB54UUUUAFFFF"
    "ABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRR"
    "RQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUyaaG3t5Li4lSKKNS7ySMFVFAySSegA71z/i3xpo3hDS5J72ZJbwqDDYo4EkpOQDj"
    "+Fcg5YjHB6nAPz54u8c634wvD9tl8qxSQyQWUf3I+MDJxl2x3Pq2AAcV52NzKnhvd3l2/wAz6PJeG8TmT5/hp93+i6/l59D1Pxd8"
    "ZdP0yU2XhiOHU7gZD3MhbyYyGxgAYMmQDyCBypBbkV4zrXiLW/EV4LnWtSmu3X7gc4ROADtQYVc7RnAGcZNZlFfMYrHVsS/fenbo"
    "fp+V5HhMuj+5j738z1f/AAPRWCiiiuM9gKKKKACiiigAooooAKKKKACiiigAooooAKu6Xq+p6JqK32k301pcLj54mxuGQdrDoy5A"
    "yDkHHIqlRTTcXdEzhGcXGaume0+EvjUsjx2Pi6FIgFI/tCBSQSAMb4wDySG5XjJA2gZNeu2l5aX9ml3Y3UN1bvnZNA4dGwcHBHB5"
    "BH4V8c1teG/FWt+FNRa70a78rzNolhdd0coBzhgfxGRggE4IzXtYTOZ0/drarv1/4J8Tm/BlGvepgnyS7fZf+X4ryR9ZUVx/gz4i"
    "aN4vt/LBSw1IMVNjLKCzjBIKHA3jAJOBkYORjBPYV9LSqwqxU4O6PzXFYSthajo148sl0/r8wooorQ5wooooAKKKKACiiigAoooo"
    "AKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKK"
    "KACiiigArzbx/wDFKy0K3uNJ0CdLnWAxidwuUtTjkknhm5wFGQCDu6bTn/E34m/2d53hvw3cf6byl1eRn/UeqIf7/qf4eg+b7vhl"
    "eBmWa8jdKi9er/yPvuG+FfbJYvGr3d1Hv5vy7Lr6b2tR1G91bVJ9R1G5e4up23ySv1J/oAMAAcAAAVVoor5ttt3Z+lRioJRirJBR"
    "RRSKCiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKAHwzTW9xHcW8rxSxsHSSNirIwOQQR0IPevbfAXxdhukOmeMbt"
    "Irnd+5vygVJMnG1wowhGfvcLgc4Iy3h9FdWFxdTDS5oP5dDzM0yjD5lS9nXWvRrdej/NH2ZRXhnwy+Jv9neT4b8SXH+hcJa3kh/1"
    "Hojn+56H+Hofl+77nX2GExcMTDnh812PxvNsprZZWdKrt0fRr+t10Ciiiuo8wKKKKACiiigAooooAKKKKACiiigAooooAKKKKACi"
    "iigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACvKfil8SJtHeXwxoTvHflR"
    "9puhkGBWAIVD/eIIO7sDxzyvQfEjxxD4T8Ptb2dyg1m5X/Ro9ofy1zgyMOwAzjOct2IDY+bJppri4kuLiV5ZZGLvJIxZnYnJJJ6k"
    "nvXh5tmHs17Gm9er7f8ABPuuE+HliX9cxK9xfCn1ff0X4v01ZRRRXy5+oBRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUA"
    "FFFFABRRRQAUUUUAFFFFABXrnws+JE1tcWvhTXHeWCRlhsrjlmiYnCxN6qTgA/w9Pu/d8jorow2Jnh5qcP8Ahzz8yy2jmFB0Ky9H"
    "1T7o+zKK8z+FPj7+3NOGg61fb9Whz5LyDDXEQH97PzOOc9CRg8kMa9Mr7bD14V4KpDZn4lmGAq4CvLD1lqvua7ryCiiitjiCiiig"
    "AooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooo"
    "oAKz9c1my8PeH7rWdRZxbW6hm8tdzMSQAAPUkgc8c8kDmtCvAPjL4o/tTxQmgWk26007/W7Wyrznr0JB2jC8gEEuK48dilhqTn16"
    "ep7GRZU8yxcaP2VrJ+X/AAdjhdf1/U/EuuS6rqs/mTPwqrwka9kQdlGf5k5JJrMoor4mUnJuUndn7fTpwpQUIKyWyCiiipLCiiig"
    "AooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigC1p2o3uk6pBqOnXL291A2+OVOoP9QRkEHggk"
    "GvqLwZ4nt/FvhKDVIvlmH7q5jCFQkwALAZJ+XkEcngjPOQPlOuz+GXij/hGfHMP2ibZYXuLe53NhVyflkOSANrdSc4Uv616eV4x0"
    "KvLL4X/Vz5jijJlj8M6kF+8hqvNdV/l5+p9M0UUV9ifjgUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFF"
    "FFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFAHM+PvEv8Awivga61GJsXcn+j2vH/LVgcHoR8oDNg8HbjvXyzX"
    "o3xl19NV8cppltP5lvpsflMBtKiZjl8EcngIpB6FSMevnNfH5tifbV3FbR0/zP2LhLLVg8Cqkl71TV+nRfdr6thRRRXln1AUUUUA"
    "FFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQB9GfCLxL/bngZdOnbN3pe23bjr"
    "Fj92eAB0BXHJ+TJ616BXzB8NtfTw98RbK6uJ/JtJ82twx242v0JLfdUOEYnPRT9D9P19jlWJ9tQSe8dP8j8b4ry1YLHOUF7s/eX6"
    "r79fRoKKKK9M+ZCiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigA"
    "ooooAKKKKACs/XdVh0Pw1favPsK2sLShHcIHYD5U3HoWOAPcjrWhXl/xv1lrLwdaaNEzq2oTbnwoKtHHgkEnkHc0ZGPQ89jz4ut7"
    "GjKp2X/DHoZVg/ruMp4fpJ6+m7/C54NNNNcXElxcSvLLIxd5JGLM7E5JJPUk96ZRRXwZ+8pW0QUUUUDCiiigAooooAKKKKACiiig"
    "AooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACvqb4fa3/AG/8OtNvXl33CR/Z5y0vmPvT5SXPXcwA"
    "fB5+Ydep+Wa9j+BWssLjVPD0jOVZRexAKNqkEI+T1ycx4HT5T07+tk1b2dfle0tD5LjLBe3wHtVvB3+T0f6P5HtNFFFfXH5EFFFF"
    "ABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFfOfxlv/"
    "ALZ8UJbfytn2K2it927O/IMmenH+sxjnpnvX0ZXyHr19DqnirU9Tt1dYrq7lnRZAAwVnLAHBPODXiZ5U5aUYd3+R9xwLhufF1Kz+"
    "zG3zb/yTM+iiivlj9SCiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACi"
    "iigArpvh5f8A9m/FDRbjyvN33It9u7bjzQY89O2/OO+McVzNFXTm6c1NdHcxxNBV6M6MtpJr71Y+zKKq6bfQ6po1pqdurrFdQpOi"
    "yABgrKGAOCecGrVfoCaauj+fZRcW4y3QUUUUyQooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiii"
    "gAooooAKKKKACiiigAooooAKKKKAM/Xr6bS/Cup6nbqjS2tpLOiyAlSyoWAOCOMivkOvqb4h3/8AZvwv1q48rzd9sbfbu2480iPP"
    "TtvzjvjHFfLNfMZ9K9SEfL+vyP07gOlbD1alt5Jfcv8AghRRRXhH3gUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRR"
    "QAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFAH1H8N76bUfhXotxOqKywmABAQNsbGNTyeuEGffNdTXn/AMGr/wC2fC+K"
    "38rZ9iuZbfduzvyRJnpx/rMY56Z716BX3eDlzUIPyR+D5xS9ljq0LW96X3X0/AKKKK6TzQooooAKKKKACiiigAooooAKKKKACiii"
    "gAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKAOM+K/wDySHV/+2P/AKPSvmavpn4r/wDJIdX/AO2P"
    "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"
    "lWg/8/8A/wCQn/wryzxpdar4k8RvNHb4s4MxW6iThlz9/BPBbjsOAB2zXrZLw7ia+Jj9YpSjBau6av5a9/yPn+JeMsDhMDL6nXjO"
    "pLRcsk7X+1o3a3TzscfLLJNM800jSSOxZ3c5LE8kk9zTav8A9i6l/wA+3/j6/wCNH9i6l/z7f+Pr/jX6qqclokfgjrRbu5fiUKKv"
    "/wBi6l/z7f8Aj6/40f2LqX/Pt/4+v+NHJLsL2sP5kUKKv/2LqX/Pt/4+v+NH9i6l/wA+3/j6/wCNHJLsHtYfzIoUVf8A7F1L/n2/"
    "8fX/ABo/sXUv+fb/AMfX/Gjkl2D2sP5kUKKv/wBi6l/z7f8Aj6/40f2LqX/Pt/4+v+NHJLsHtYfzIoUVf/sXUv8An2/8fX/Gj+xd"
    "S/59v/H1/wAaOSXYPaw/mRQoq/8A2LqX/Pt/4+v+NH9i6l/z7f8Aj6/40ckuwe1h/MihRV/+xdS/59v/AB9f8aP7F1L/AJ9v/H1/"
    "xo5Jdg9rD+ZFCir/APYupf8APt/4+v8AjR/Yupf8+3/j6/40ckuwe1h/MihRV/8AsXUv+fb/AMfX/Gj+xdS/59v/AB9f8aOSXYPa"
    "w/mRQoq//Yupf8+3/j6/40Uckuwe1h/Mif8A4SK9/wCeVv8A98n/ABo/4SK9/wCeVv8A98n/ABrJop+0l3F7Cn2Nb/hIr3/nlb/9"
    "8n/Gj/hIr3/nlb/98n/Gsmij2ku4ewp9jW/4SK9/55W//fJ/xo/4SK9/55W//fJ/xrJoo9pLuHsKfY1v+Eivf+eVv/3yf8aP+Eiv"
    "f+eVv/3yf8ayaKPaS7h7Cn2Nb/hIr3/nlb/98n/Gj/hIr3/nlb/98n/Gsmij2ku4ewp9jW/4SK9/55W//fJ/xo/4SK9/55W//fJ/"
    "xrJoo9pLuHsKfY1v+Eivf+eVv/3yf8aP+Eivf+eVv/3yf8ayaKPaS7h7Cn2Nb/hIr3/nlb/98n/Gj/hIr3/nlb/98n/Gsmij2ku4"
    "ewp9jW/4SK9/55W//fJ/xo/4SK9/55W//fJ/xrJoo9pLuHsKfY1v+Eivf+eVv/3yf8aP+Eivf+eVv/3yf8ayaKPaS7h7Cn2Nb/hI"
    "r3/nlb/98n/Gj/hIr3/nlb/98n/Gsmij2ku4ewp9jqvD+s2t3r8Nrrjpb2kuVM8bbPLbsSSCMZ47YznOBXp//CEaV/z8Xn/fa/8A"
    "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"
    "6cv/ACJ/9ajlp9w5638v4mR9hvf+fO4/79mj7De/8+dx/wB+zWv/AMJJ/wBOX/kT/wCtR/wkn/Tl/wCRP/rUctPuHPW/l/EyPsN7"
    "/wA+dx/37NH2G9/587j/AL9mtf8A4ST/AKcv/In/ANaj/hJP+nL/AMif/Wo5afcOet/L+JkfYb3/AJ87j/v2aPsN7/z53H/fs1r/"
    "APCSf9OX/kT/AOtR/wAJJ/05f+RP/rUctPuHPW/l/EyPsN7/AM+dx/37NH2G9/587j/v2a1/+Ek/6cv/ACJ/9aj/AIST/py/8if/"
    "AFqOWn3Dnrfy/iZH2G9/587j/v2aPsN7/wA+dx/37Na//CSf9OX/AJE/+tR/wkn/AE5f+RP/AK1HLT7hz1v5fxMj7De/8+dx/wB+"
    "zR9hvf8AnzuP+/ZrX/4ST/py/wDIn/1qP+Ek/wCnL/yJ/wDWo5afcOet/L+JkfYb3/nzuP8Av2aPsN7/AM+dx/37Na//AAkn/Tl/"
    "5E/+tR/wkn/Tl/5E/wDrUctPuHPW/l/EyPsN7/z53H/fs0fYb3/nzuP+/ZrX/wCEk/6cv/In/wBaj/hJP+nL/wAif/Wo5afcOet/"
    "L+JkfYb3/nzuP+/Zo+w3v/Pncf8Afs1r/wDCSf8ATl/5E/8ArUf8JJ/05f8AkT/61HLT7hz1v5fxMj7De/8APncf9+zR9hvf+fO4"
    "/wC/ZrX/AOEk/wCnL/yJ/wDWo/4ST/py/wDIn/1qOWn3Dnrfy/iZH2G9/wCfO4/79mj7De/8+dx/37Na/wDwkn/Tl/5E/wDrUf8A"
    "CSf9OX/kT/61HLT7hz1v5fxMj7De/wDPncf9+zR9hvf+fO4/79mtf/hJP+nL/wAif/Wo/wCEk/6cv/In/wBajlp9w5638v4mR9hv"
    "f+fO4/79mj7De/8APncf9+zWv/wkn/Tl/wCRP/rUf8JJ/wBOX/kT/wCtRy0+4c9b+X8TI+w3v/Pncf8Afs0fYb3/AJ87j/v2a1/+"
    "Ek/6cv8AyJ/9aj/hJP8Apy/8if8A1qOWn3Dnrfy/iZH2G9/587j/AL9mitf/AIST/py/8if/AFqKOWn3Dnrfy/iYNFb3/CN/9Pv/"
    "AJD/APr0f8I3/wBPv/kP/wCvS9jPsV9Zp9zBore/4Rv/AKff/If/ANej/hG/+n3/AMh//Xo9jPsH1mn3MGit7/hG/wDp9/8AIf8A"
    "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"
    "f+Eisv8Anlcf98j/ABo/4SKy/wCeVx/3yP8AGuaoo9vIPqtM6X/hIrL/AJ5XH/fI/wAaP+Eisv8Anlcf98j/ABrmqKPbyD6rTOl/"
    "4SKy/wCeVx/3yP8AGj/hIrL/AJ5XH/fI/wAa5qij28g+q0zpf+Eisv8Anlcf98j/ABo/4SKy/wCeVx/3yP8AGuaoo9vIPqtM6X/h"
    "IrL/AJ5XH/fI/wAaP+Eisv8Anlcf98j/ABrmqKPbyD6rTOl/4SKy/wCeVx/3yP8AGj/hIrL/AJ5XH/fI/wAa5qij28g+q0zpf+Ei"
    "sv8Anlcf98j/ABo/4SKy/wCeVx/3yP8AGuaoo9vIPqtM6X/hIrL/AJ5XH/fI/wAaP+Eisv8Anlcf98j/ABrmqKPbyD6rTOl/4SKy"
    "/wCeVx/3yP8AGj/hIrL/AJ5XH/fI/wAa5qij28g+q0zpf+Eisv8Anlcf98j/ABo/4SKy/wCeVx/3yP8AGuaoo9vIPqtM6X/hIrL/"
    "AJ5XH/fI/wAaK5qij28g+q0wooorE6QooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooA"
    "KKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKK"
    "ACiiigAooooAKKKKACiiigAooooA/9k=")


def record(folder):
    """Every different picture of the screen, half as large, with its time."""

    import ctypes
    from ctypes import wintypes
    user32, gdi32, dwmapi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("dwmapi")
    p, n = ctypes.c_void_p, ctypes.c_int
    user32.SetProcessDPIAware()
    user32.GetDC.restype = gdi32.CreateCompatibleDC.restype = gdi32.CreateDIBSection.restype = p
    user32.GetDC.argtypes = gdi32.CreateCompatibleDC.argtypes = (p,)
    gdi32.SelectObject.argtypes = (p, p)
    gdi32.CreateDIBSection.argtypes = (p, p, wintypes.UINT, p, p, wintypes.DWORD)
    gdi32.StretchBlt.argtypes = (p, n, n, n, n, p, n, n, n, n, wintypes.DWORD)
    width, height = 400, 620
    header = (wintypes.DWORD * 13)(40, width, -height & 0xffffffff, 1 | 32 << 16)
    address, screen = p(), user32.GetDC(None)
    context = gdi32.CreateCompatibleDC(screen)
    gdi32.SelectObject(context, gdi32.CreateDIBSection(context, header, 0, ctypes.byref(address), None, 0))
    gdi32.SetStretchBltMode(p(context), 3)
    frames, all_times = [], []

    while not os.path.exists(os.path.join(folder, "end")):
        dwmapi.DwmFlush()
        moment = time.perf_counter()
        gdi32.StretchBlt(context, 0, 0, width, height, screen, 600, 20, 400, 620, 0x40CC0020)
        pixels = ctypes.string_at(address, width * height * 4)
        all_times.append(moment)

        if not frames or frames[-1][1] != pixels:
            frames.append((moment, pixels))

    from gi.repository import GdkPixbuf, GLib
    events = [line.split(" ", 1) for line in open(os.path.join(folder, "events"), encoding="utf-8")]
    events = [(float(moment), name.strip()) for moment, name in events]

    for moment, name in events:
        print("PROBE event", round(moment * 1000), name)

    for click, name in events:
        if not name.startswith("click") or "skip" in name:
            continue

        taken = [round((moment - click) * 1000) for moment in all_times if -0.05 < moment - click < 0.45]
        print("PROBE taken", name[6:], taken)

        for moment, pixels in frames:
            if -0.05 < moment - click < 0.45:
                data = bytearray(pixels)
                data[0::4], data[2::4], data[3::4] = pixels[2::4], pixels[0::4], b"\xff" * (len(data) // 4)
                picture = GdkPixbuf.Pixbuf.new_from_bytes(
                    GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, True, 8, width, height, width * 4)
                picture = picture.composite_color_simple(width, height, 0, 255, 8, 0, 0)
                _ok, jpeg = picture.save_to_bufferv("jpeg", ["quality"], ["82"])
                print("PROBE frame", name[6:], round((moment - click) * 1000), base64.b64encode(jpeg).decode())


def sample(folder):
    """What is at two points of the player, as fast as the screen changes, and which window Windows says is there."""

    import ctypes
    from ctypes import wintypes
    user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    user32.SetProcessDPIAware()
    user32.GetDC.restype = wintypes.HDC
    gdi32.GetPixel.argtypes, gdi32.GetPixel.restype = (wintypes.HDC, wintypes.INT, wintypes.INT), wintypes.DWORD
    user32.WindowFromPoint.restype = user32.GetAncestor.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = (wintypes.POINT,)
    user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    screen = user32.GetDC(None)
    rows = []

    while not os.path.exists(os.path.join(folder, "end")):
        root = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(760, 200)), 2)
        row = (root, ())

        if not rows or rows[-1][1:] != row:
            rows.append((time.perf_counter(), *row))

        time.sleep(0.0005)

    events = [line.split(" ", 1) for line in open(os.path.join(folder, "events"), encoding="utf-8")]
    lines = [(float(moment), name.strip()) for moment, name in events]
    clicks = [moment for moment, name in lines if name.startswith("click")]
    lines += [(moment, f"        SCREEN {root} {colours}") for moment, root, colours in rows]

    for moment, text in sorted(lines):
        click = next((click for click in clicks if -0.1 < moment - click < 0.45), None)

        if click is not None:
            print("PROBE trace", round((moment - click) * 1000, 1), text, flush=True)


def steps(window, folder, log_event):

    from unittest.mock import Mock
    from pynicotine import sdaudio
    from pynicotine.config import config
    from pynicotine.gtkgui import sdplayer, sdplayerwindow
    from pynicotine.gtkgui.widgets import sdcoverflight

    class Backend:
        state = None

        def open(self, _path):
            self.state = sdaudio.PLAYING
            return True

        def close(self):
            self.state = sdaudio.EMPTY

        def get_state(self):
            return self.state

        def get_position(self):
            return 1.0

        def get_duration(self):
            return 200.0

        def __getattr__(self, _name):
            return Mock(return_value=None)

    sdplayer.sdaudio.get_backend = Backend
    sdplayer.MiniPlayer._start_media_keys = sdplayer.MiniPlayer._give_equalizer = lambda *_args: None
    config.sections["souldigger"].update(player_enabled=True, player_window_position=[640, 60])
    player = window.sd_player
    player.update_enabled()
    songs = [os.path.join(folder, "album", name) for name in ("a.wav", "b.wav")]
    player.play_file(songs[0], songs)
    yield 2500
    print("PROBE texture", player.get_cover_texture(), "place", player.get_cover_place(),
          "can fly", sdcoverflight.can_fly(), "size", window.widget.get_width(), window.widget.get_height(),
          window.widget.get_css_classes(), flush=True)

    def follow(owner, name):
        original = getattr(owner, name)

        def run(*args, **kwargs):
            log_event(name)
            result = original(*args, **kwargs)
            log_event(name + " done")
            return result

        setattr(owner, name, run)

    for owner, name in ((sdplayerwindow.PlayerWindow, "_on_opened"), (sdplayerwindow.PlayerWindow, "_on_flown_in"),
                        (sdplayerwindow.PlayerWindow, "_on_flown_out"), (sdplayerwindow.PlayerWindow, "present"),
                        (sdcoverflight.CoverFlight, "finish"), (sdcoverflight._compositor.__class__, "fly"),
                        (sdplayerwindow.PlayerWindow, "on_cover_here")):
        if hasattr(owner, name):
            follow(owner, name)

    follow(player.cover_button, "set_away")
    sdcoverflight.log = Mock(add_debug=lambda *args: print("PROBE error", args, flush=True))

    from gi.repository import Gtk
    from pynicotine.gtkgui.sdlayout import animations_enabled
    print("PROBE animations", animations_enabled(), flush=True)

    import ctypes
    user32 = ctypes.WinDLL("user32")

    def point(place):
        user32.SetCursorPos(round(place.left + place.size / 2), round(place.top + place.size / 2))

    def button(is_down):
        user32.mouse_event(2 if is_down else 4, 0, 0, 0, 0)

    if os.environ["SD_VERSION"] == "old":
        player.__class__._hold_window = lambda *_args: None

    def click(name):
        log_event("click " + name)
        if name.startswith("open"):
            player.on_cover_clicked()
        else:
            player.window_view.close()

    from pynicotine.gtkgui.widgets.sdcoverflight import get_screen_place
    version = os.environ["SD_VERSION"]
    follow(sdplayerwindow.PlayerWindow, "stay_over")
    follow(sdplayerwindow.PlayerWindow, "_hide_at_once")
    follow(sdplayer.MiniPlayer, "on_cover_clicked")
    window.widget.connect("notify::is-active", lambda widget, _p: log_event(f"main active {widget.is_active()}"))
    place = player.get_cover_place()

    for number in range(8):
        point(place)
        yield 500
        player.on_cover_clicked()
        yield 1100
        view = player.window_view
        point(get_screen_place(view.stage))
        yield 200
        button(True)
        yield 60
        button(False)
        yield 300
        point(place)
        yield 500
        log_event(f"click close{number}{version}")
        button(True)
        yield 90
        button(False)
        yield 900

        if view.is_visible():
            print("PROBE still open", number, flush=True)

    # Which is over which: with the pointer there, when it leaves, and with another program
    from ctypes import wintypes
    user32.GetWindow.restype = user32.FindWindowW.restype = wintypes.HWND
    user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
    user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    own, main = (wintypes.HWND(widget.get_surface().get_handle()) for widget in (view.widget, window.widget))

    def tell(name):

        over, found = [], user32.GetWindow(own, 3)  # GW_HWNDPREV

        while found:
            over.append(found)
            found = user32.GetWindow(wintypes.HWND(found), 3)

        print("PROBE order", name, "topmost", bool(user32.GetWindowLongW(own, -20) & 8), "main over", main.value in over,
              "other over", (user32.FindWindowW(None, "ProbeOther") or 1) in over, "held", view._is_held_over,
              "covered", view.is_covered(), "cover away", player.cover_button.has_css_class("sd-away"), flush=True)

    for number in range(2):
        user32.SetCursorPos(500, 300)
        yield 300
        view.present()
        yield 1500
        tell("open")
        point(place)
        yield 400
        tell("pointer on the button")

        if number == 0:
            user32.SetCursorPos(500, 300)
            yield 400
            tell("pointer away")
            button(True)
            yield 60
            button(False)
            yield 600
            tell("main window clicked")
            view.close()
            yield 1000
            continue

        other = subprocess.Popen([sys.executable, "-c", "import ctypes; ctypes.windll.user32.MessageBoxW("
                                  "None, 'Another program ' * 90, 'ProbeOther', 0x10000)"])
        yield 1500
        tell("another program, pointer still there")
        user32.SetCursorPos(500, 20)
        yield 400
        tell("another program, pointer away")
        other.kill()


def walk(widget):

    yield widget
    child = widget.get_first_child()

    while child is not None:
        yield from walk(child)
        child = child.get_next_sibling()


def drive(folder):

    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib

    from pynicotine.gtkgui import mainwindow
    original = mainwindow.MainWindow.__init__

    def log_event(name):
        with open(os.path.join(folder, "events"), "a", encoding="utf-8") as handle:
            handle.write(f"{time.perf_counter()} {name}\n")

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        generator = steps(self, folder, log_event)

        def go():
            try:
                GLib.timeout_add(next(generator), go)
            except StopIteration:
                os._exit(0)
            except Exception:
                import traceback
                traceback.print_exc()
                sys.stderr.flush()
                os._exit(1)

            return False

        GLib.timeout_add(3000, go)

    mainwindow.MainWindow.__init__ = init
    from pynicotine import run
    sys.argv = [sys.argv[0], "--config=" + os.path.join(folder, "config"), "--user-data=" + folder]
    run()


def prepare(folder):

    from gi.repository import GdkPixbuf, GLib
    os.mkdir(os.path.join(folder, "album"))

    with open(os.path.join(folder, "config"), "w", encoding="utf-8") as handle:
        handle.write("[server]\nlogin = 'provaw'\npassw = 'x'\nauto_connect_startup = False\n[ui]\nwidth = 1000\n"
                     "height = 690\ndark_mode = True\nsd_mica = True\n[souldigger]\nwhats_new_enabled = False\n"
                     "window_size_set = True\n")

    for name in ("a.wav", "b.wav"):
        with wave.open(os.path.join(folder, "album", name), "wb") as song:
            song.setnchannels(1)
            song.setsampwidth(2)
            song.setframerate(8000)
            song.writeframes(b"".join(struct.pack("<h", int(20000 * abs(math.sin(i / 3000)) * math.sin(i / 3)))
                                      for i in range(1600000 // 20)))

    with open(os.path.join(folder, "album", "cover.jpg"), "wb") as handle:
        handle.write(base64.b64decode(COVER))


@unittest.skipUnless(sys.platform == "win32", "Only on Windows")
class ProbeTest(unittest.TestCase):

    def test_film(self):

        import ctypes
        user32 = ctypes.WinDLL("user32")
        user32.SystemParametersInfoW.argtypes = (ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint)
        print("PROBE animations", user32.SystemParametersInfoW(0x103F, 0, 1, 3),  # UI effects
              user32.SystemParametersInfoW(0x1043, 0, 1, 3),  # those of the controls
              user32.SystemParametersInfoW(0x49, 8, (ctypes.c_uint * 2)(8, 1), 3))  # those of the windows
        import winreg
        path = "Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize"
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_ALL_ACCESS) as key:
            try:
                print("PROBE transparency", winreg.QueryValueEx(key, "EnableTransparency"))
            except OSError as error:
                print("PROBE transparency", error)
            winreg.SetValueEx(key, "EnableTransparency", 0, winreg.REG_DWORD, 1)
        user32.SendMessageTimeoutW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_wchar_p,
                                               ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p)
        user32.SendMessageTimeoutW(0xFFFF, 0x1A, None, "ImmersiveColorSet", 2, 2000, None)
        for version in ("new",):
            folder = tempfile.mkdtemp()
            prepare(folder)
            environment = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONPATH": os.getcwd(),
                           "SD_VERSION": version}
            recorder = subprocess.Popen([sys.executable, __file__, "record", folder], env=environment)
            sampler = subprocess.Popen([sys.executable, __file__, "sample", folder], env=environment)
            time.sleep(1)

            try:
                subprocess.run([sys.executable, __file__, "drive", folder], env=environment, timeout=120, check=False)
            except subprocess.TimeoutExpired:
                print("PROBE timeout")

            with open(os.path.join(folder, "end"), "w", encoding="utf-8"):
                pass

            recorder.wait(120)
            sampler.wait(60)


if __name__ == "__main__":
    {"record": record, "drive": drive, "sample": sample}[sys.argv[1]](sys.argv[2])
