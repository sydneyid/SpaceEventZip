#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Mon Feb  2 12:02:18 2026

@author: sydneydolan
"""

import matplotlib.pyplot as plt

ev_stream =[0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3, 3.5, 4, 4.5, 5]
ant_cr = [2.46, 2.52, 2.67, 2.72, 2.64, 2.7, 2.73, 2.75, 2.77, 2.45, 2.6, 2.63, 2.65, 2.66]
lzma_cr =[ 1.97, 2.08 ,2.15, 2.23, 2.28, 2.35, 2.4, 2.33, 2.19 , 2.11, 2.08 ,2.06 ,2.05, 2.04]
zlib_cr = [ 1.4, 1.47, 1.53, 1.58, 1.62, 1.66 , 1.72 ,1.69, 1.6, 1.54, 1.5, 1.48, 1.47, 1.47]

plt.figure()
plt.scatter(ev_stream,ant_cr, c='b', label ='ours')
plt.plot(ev_stream,ant_cr,'--',c='b')


plt.scatter(ev_stream,lzma_cr,c='g', label ='LZMA')
plt.plot(ev_stream,lzma_cr,'--',c='g',)


plt.scatter(ev_stream,zlib_cr,c='m', label ='ZLIB')
plt.plot(ev_stream,zlib_cr,'--',c='m')


plt.xlabel('Event Stream (Mev/s)',fontsize= 16)
plt.ylabel('Compression Ratio (CR)',fontsize=16)

plt.legend(bbox_to_anchor=[0.85,-.17],ncols = 3,fontsize=12)

ax = plt.gca()
ax.axvline(x=2, color="gray", linestyle="--", alpha=0.8, label="2 Mev/s")
ax.fill_between([0, 2], ax.get_ylim()[0], ax.get_ylim()[1], alpha=0.08, color="green")
# We change the fontsize of minor ticks label 
ax.tick_params(axis='both', which='major', labelsize=12)
ax.tick_params(axis='both', which='minor', labelsize=12)